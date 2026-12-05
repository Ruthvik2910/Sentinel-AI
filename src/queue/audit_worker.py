
import time
import uuid
import signal

from src.queue.audit_queue import (
    dequeue_audit,
    acknowledge_audit,
    retry_audit,
    recover_abandoned_jobs,
    ensure_consumer_group,
)
from src.evaluation.audit_pipeline import run_audit
from src.monitoring.metrics import record_metric


running = True
RECOVERY_INTERVAL = 30


def stop_worker(signum, frame):
    """Request a graceful worker shutdown."""
    global running
    running = False
    print("\nShutdown requested. Finishing current operation...")


def process_audit_job(job: dict) -> None:
    """Execute an audit and record its processing duration."""

    call_id = job["call_id"]
    transcript = job["payload"]["transcript"]

    print(f"Processing audit: {call_id}")

    start_time = time.perf_counter()

    result = run_audit(transcript)

    if result["status"] != "completed":
        raise RuntimeError(f"Audit did not complete: {result}")

    # Calculate successful audit processing time in milliseconds.
    elapsed_ms = max(1, round((time.perf_counter() - start_time) * 1000))

    # Monitoring failures must not cause a successful audit to be retried.
    try:
        record_metric("processing_time_ms_total", elapsed_ms)
        record_metric("processing_time_samples", 1)
    except Exception as error:
        print(f"Warning: Could not record processing time: {error}")

    print(f"Audit completed: {call_id}")
    print(f"Processing time: {elapsed_ms} ms")
    print(result)


def handle_recovered_jobs(consumer_name: str) -> None:
    """Recover and process jobs abandoned by inactive workers."""

    recovered_jobs = recover_abandoned_jobs(consumer_name)

    if recovered_jobs:
        print(f"Recovered {len(recovered_jobs)} abandoned jobs.")

    for job in recovered_jobs:
        try:
            process_audit_job(job)
            acknowledge_audit(job)
            print(f"Recovered job acknowledged: {job['call_id']}")

        except Exception as error:
            print(f"Recovered audit failed: {error}")
            retry_audit(job)


def start_worker() -> None:
    """Continuously process Redis Stream jobs."""

    global running
    running = True

    signal.signal(signal.SIGINT, stop_worker)
    signal.signal(signal.SIGTERM, stop_worker)

    consumer_name = f"worker-{uuid.uuid4().hex[:8]}"

    ensure_consumer_group()

    print(f"Sentinel AI worker started: {consumer_name}")

    handle_recovered_jobs(consumer_name)

    last_recovery = time.monotonic()

    while running:
        try:
            if time.monotonic() - last_recovery >= RECOVERY_INTERVAL:
                handle_recovered_jobs(consumer_name)
                last_recovery = time.monotonic()

            job = dequeue_audit(consumer_name, timeout=1000)

            if job is None:
                continue

            try:
                process_audit_job(job)
                acknowledge_audit(job)
                print(f"Job acknowledged: {job['call_id']}")

            except Exception as error:
                print(f"Audit failed: {error}")
                retry_audit(job)

        except KeyboardInterrupt:
            stop_worker(None, None)

        except Exception as error:
            print(f"Worker error: {error}")
            time.sleep(2)

    print("Sentinel AI worker stopped cleanly.")


if __name__ == "__main__":
    start_worker()
