
import signal
import threading
import time
import uuid

from src.api.schemas import CallAuditRequest
from src.database.idempotency import (
    refresh_audit_heartbeat,
    save_audit_result,
    release_audit,
    HEARTBEAT_INTERVAL_SECONDS,
)
from src.evaluation.audit_pipeline import run_audit
from src.monitoring.metrics import record_metric
from src.queue.audit_queue import (
    dequeue_audit,
    acknowledge_audit,
    retry_audit,
    recover_abandoned_jobs,
    ensure_consumer_group,
)

running = True

RECOVERY_INTERVAL = 30
MAX_RETRIES = 3

# Stay below Gemini's observed free-tier limit of 15 requests per minute.
# A 5.2-second interval allows approximately 11.5 requests per minute.
MIN_AUDIT_INTERVAL_SECONDS = 5.2

# Track the time of the previous audit submission.
last_audit_start = 0.0

# Protect the rate limiter if multiple threads call it in this process.
rate_limit_lock = threading.Lock()


def stop_worker(signum, frame):
    """Request a graceful worker shutdown."""
    global running
    running = False
    print("\nShutdown requested. Finishing current operation...")


def wait_for_audit_slot():
    """Wait until the next audit is allowed by the local rate limiter."""
    global last_audit_start

    with rate_limit_lock:
        current_time = time.monotonic()

        # Calculate the remaining delay since the previous audit started.
        elapsed = current_time - last_audit_start
        remaining = MIN_AUDIT_INTERVAL_SECONDS - elapsed

        # Wait when the previous audit started too recently.
        if remaining > 0:
            print(
                f"Gemini rate limiter: waiting {remaining:.2f} seconds."
            )
            time.sleep(remaining)

        # Record the start time for the next audit.
        last_audit_start = time.monotonic()


def _start_heartbeat(job: dict):
    """Keep the reservation alive while an audit is running."""
    stop_event = threading.Event()
    ownership_lost = threading.Event()

    def heartbeat():
        while not stop_event.wait(HEARTBEAT_INTERVAL_SECONDS):
            try:
                refreshed = refresh_audit_heartbeat(
                    job["call_id"],
                    job["fingerprint"],
                    job["reservation_token"],
                )

                if not refreshed:
                    ownership_lost.set()
                    break

            except Exception as error:
                print(
                    f"Heartbeat warning for {job['call_id']}: {error}"
                )
                ownership_lost.set()
                break

    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()

    return stop_event, ownership_lost, thread


def process_audit_job(job: dict) -> dict:
    """Run and persist one queued audit."""
    call_id = job["call_id"]

    # Verify that the job contains valid reservation ownership data.
    if not job.get("fingerprint") or not job.get("reservation_token"):
        raise ValueError(
            "Audit job is missing reservation ownership data."
        )

    # Validate the incoming request.
    request = CallAuditRequest.model_validate(job["payload"])

    print(f"Processing audit: {call_id}")

    # Apply request pacing before invoking the audit pipeline.
    wait_for_audit_slot()

    start_time = time.perf_counter()

    # Start the reservation heartbeat.
    stop_event, ownership_lost, heartbeat_thread = _start_heartbeat(job)

    try:
        # Run deterministic rules and semantic evaluation.
        result = run_audit(
            request.transcript,
            use_semantic=True,
        )

        # Stop processing if this worker no longer owns the reservation.
        if ownership_lost.is_set():
            raise RuntimeError(
                f"Reservation ownership lost for audit: {call_id}"
            )

        # Persist the result before acknowledging the Redis message.
        save_audit_result(
            call_id,
            job["fingerprint"],
            job["reservation_token"],
            result,
        )

    finally:
        # Stop and clean up the heartbeat thread.
        stop_event.set()
        heartbeat_thread.join(timeout=2)

    # Calculate total processing time.
    elapsed_ms = max(
        1,
        round((time.perf_counter() - start_time) * 1000),
    )

    # Record processing metrics without interrupting the audit.
    try:
        record_metric("processing_time_ms_total", elapsed_ms)
        record_metric("processing_time_samples", 1)
    except Exception as error:
        print(f"Metrics warning: {error}")

    print(f"Audit saved: {call_id}")
    print(f"Audit status: {result.get('status')}")
    print(f"Semantic status: {result.get('semantic_status')}")
    print(f"Processing time: {elapsed_ms} ms")

    return result


def handle_job(job: dict) -> None:
    """Process a job, acknowledge success, or retry unexpected failures."""
    try:
        process_audit_job(job)

        # Acknowledge after the result has been persisted.
        acknowledge_audit(job)

    except Exception as error:
        print(f"Audit failed: {job['call_id']} - {error}")

        next_attempt = job["attempts"] + 1

        # Release the reservation if this is the final retry.
        if next_attempt >= MAX_RETRIES:
            try:
                release_audit(
                    job["call_id"],
                    job.get("fingerprint", ""),
                    job.get("reservation_token", ""),
                )
            except Exception as release_error:
                print(
                    f"Reservation release warning: {release_error}"
                )

        # Retry or move the job to the failed queue.
        try:
            retry_audit(job, max_retries=MAX_RETRIES)
        except Exception as retry_error:
            print(f"Retry handling failed: {retry_error}")


def handle_recovered_jobs(consumer_name: str) -> None:
    """Recover and process jobs abandoned by previous workers."""
    recovered_jobs = recover_abandoned_jobs(consumer_name)

    if recovered_jobs:
        print(f"Recovered {len(recovered_jobs)} abandoned job(s).")

    for job in recovered_jobs:
        handle_job(job)


def start_worker() -> None:
    """Start the Redis Stream audit worker."""
    global running
    running = True

    # Register graceful shutdown handlers.
    signal.signal(signal.SIGINT, stop_worker)
    signal.signal(signal.SIGTERM, stop_worker)

    # Generate a unique Redis consumer name.
    consumer_name = f"worker-{uuid.uuid4().hex[:8]}"

    print("Starting Sentinel AI audit worker...")
    print(f"Consumer: {consumer_name}")
    print(
        "Gemini rate limit: "
        f"one audit every {MIN_AUDIT_INTERVAL_SECONDS} seconds."
    )

    # Initialize the Redis consumer group.
    ensure_consumer_group()

    # Recover previously abandoned jobs.
    handle_recovered_jobs(consumer_name)

    last_recovery = time.monotonic()

    while running:
        try:
            # Periodically recover jobs abandoned by inactive workers.
            if time.monotonic() - last_recovery >= RECOVERY_INTERVAL:
                handle_recovered_jobs(consumer_name)
                last_recovery = time.monotonic()

            # Wait for a new Redis Stream job.
            job = dequeue_audit(
                consumer_name,
                timeout=5000,
            )

            if job is not None:
                handle_job(job)

        except Exception as error:
            print(f"Worker error: {error}")
            time.sleep(2)

    print("Sentinel AI worker stopped.")


if __name__ == "__main__":
    start_worker()
