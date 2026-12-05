
# Import FastAPI components.
from fastapi import FastAPI, HTTPException

# Import JSONResponse for custom HTTP status codes.
from fastapi.responses import JSONResponse

# Manage application startup and shutdown.
from contextlib import asynccontextmanager

# Import threading utilities for reservation ownership.
from threading import Event, Thread

# Import logging.
import logging

# Measure audit processing duration.
from time import perf_counter

# Import policy validation.
from src.policies.policy_validator import validate_policy_registry

# Import application settings.
from src.config import settings

# Import audit request schema.
from src.api.schemas import CallAuditRequest

# Import ingestion and audit processing functions.
from src.ingestion.ingestion_service import (
    process_audit_request,
    reserve_call_audit,
)

from src.evaluation.audit_pipeline import run_audit

# Import reservation, persistence, and retrieval functions.
from src.database.idempotency import (
    refresh_audit_heartbeat,
    save_audit_result,
    release_audit,
    get_audit_record,
    HEARTBEAT_INTERVAL_SECONDS,
)

# Import monitoring functions.
from src.monitoring.metrics import (
    get_metrics,
    record_metric,
)

# Import asynchronous queue function.
from src.queue.audit_queue import enqueue_audit


# Create application logger.
logger = logging.getLogger(__name__)


def safe_record_metric(name: str, amount: int = 1) -> None:
    """Record metrics without interrupting audit processing."""
    try:
        record_metric(name, amount)
    except Exception:
        logger.exception("Failed to record metric: %s", name)


def maintain_reservation_heartbeat(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
    stop_event: Event,
    ownership_lost: Event,
):
    """Maintain reservation ownership while an audit is running."""
    while not stop_event.wait(HEARTBEAT_INTERVAL_SECONDS):
        try:
            refreshed = refresh_audit_heartbeat(
                call_id,
                fingerprint,
                reservation_token,
            )

            if not refreshed:
                ownership_lost.set()
                logger.warning(
                    "Reservation ownership lost for call_id=%s",
                    call_id,
                )
                return

        except Exception:
            ownership_lost.set()
            logger.exception(
                "Heartbeat failed for call_id=%s",
                call_id,
            )
            return


# Validate policies before application startup.
@asynccontextmanager
async def lifespan(app: FastAPI):
    policy_errors = validate_policy_registry()

    if policy_errors:
        raise RuntimeError(
            "Invalid Sentinel AI policy configuration: "
            + "; ".join(policy_errors)
        )

    yield


# Create FastAPI application.
app = FastAPI(
    title=settings.APP_NAME,
    description="AI Voice Agent Safety and Invariant Verification Framework.",
    version="1.0.0",
    lifespan=lifespan,
)


# Root endpoint.
@app.get("/")
def root():
    return {
        "message": "Welcome to Sentinel AI",
        "status": "running",
    }


# Health endpoint.
@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
    }


# Monitoring endpoint.
@app.get("/metrics")
def metrics_endpoint():
    try:
        return {
            "status": "success",
            "metrics": get_metrics(),
        }

    except Exception:
        logger.exception("Failed to retrieve monitoring metrics")

        raise HTTPException(
            status_code=503,
            detail="Monitoring metrics are temporarily unavailable.",
        )


# Submit and execute an audit synchronously.
@app.post("/audit")
def submit_audit(request: CallAuditRequest):

    fingerprint, reservation = reserve_call_audit(request)

    # Reject reuse of a call ID with different content.
    if reservation["status"] == "conflict":
        raise HTTPException(
            status_code=409,
            detail="This call_id has already been used with different request data.",
        )

    # Reject an audit that is already running.
    if reservation["status"] == "in_progress":
        raise HTTPException(
            status_code=409,
            detail="An audit for this call_id is already in progress. Retry later.",
            headers={"Retry-After": "1"},
        )

    # Return the cached result for an identical completed audit.
    if reservation["status"] == "completed":
        cached_result = reservation["result"].copy()
        cached_result["duplicate"] = True
        return cached_result

    # A new audit has been successfully reserved.
    safe_record_metric("accepted")

    reservation_token = reservation["reservation_token"]

    # Start measuring actual audit processing time.
    start_time = perf_counter()

    # Create heartbeat coordination events.
    heartbeat_stop = Event()
    ownership_lost = Event()

    heartbeat_thread = Thread(
        target=maintain_reservation_heartbeat,
        args=(
            request.call_id,
            fingerprint,
            reservation_token,
            heartbeat_stop,
            ownership_lost,
        ),
        daemon=True,
    )

    heartbeat_thread.start()

    # Prevent duplicate failure counter increments.
    failure_recorded = False

    try:
        try:
            # Execute deterministic and semantic evaluation.
            result = process_audit_request(
                request,
                audit_function=run_audit,
            )

        finally:
            # Stop and join the heartbeat thread.
            heartbeat_stop.set()
            heartbeat_thread.join()

        # Verify reservation ownership.
        if ownership_lost.is_set():
            raise HTTPException(
                status_code=409,
                detail="Audit reservation ownership was lost. Retry the request.",
            )

        # Handle invariant verification failures.
        if result["status"] == "failed":
            release_audit(
                request.call_id,
                fingerprint,
                reservation_token,
            )

            safe_record_metric("failed")
            failure_recorded = True

            raise HTTPException(
                status_code=500,
                detail={
                    "message": "Audit invariant verification failed",
                    "violations": result["invariant_violations"],
                },
            )

        # Handle incomplete semantic evaluation.
        if result["status"] == "incomplete":
            release_audit(
                request.call_id,
                fingerprint,
                reservation_token,
            )

            safe_record_metric("failed")
            failure_recorded = True

            raise HTTPException(
                status_code=503,
                detail={
                    "message": "Audit incomplete: semantic evaluation failed.",
                    "status": result["status"],
                    "call_id": request.call_id,
                    "agent_id": request.agent_id,
                    "policy_version": request.policy_version,
                    "findings": result["findings"],
                    "total_findings": result["total_findings"],
                    "semantic_status": result["semantic_status"],
                    "semantic_error": result["semantic_error"],
                },
            )

        # Construct successful audit response.
        response = {
            "message": "Call audited successfully",
            "status": result["status"],
            "call_id": request.call_id,
            "agent_id": request.agent_id,
            "policy_version": request.policy_version,
            "transcript_messages": len(request.transcript),
            "total_findings": result["total_findings"],
            "findings": result["findings"],
            "invariant_violations": result["invariant_violations"],
            "semantic_status": result["semantic_status"],
            "duplicate": False,
        }

        # Persist result while this worker owns the reservation.
        save_audit_result(
            request.call_id,
            fingerprint,
            reservation_token,
            response,
        )

        # Record successful completion.
        safe_record_metric("completed")

        return response

    except HTTPException:
        # Count HTTP failures that were not already counted.
        if not failure_recorded:
            safe_record_metric("failed")

        raise

    except Exception:
        # Release reservation after unexpected errors.
        release_audit(
            request.call_id,
            fingerprint,
            reservation_token,
        )

        safe_record_metric("failed")

        logger.exception(
            "Unexpected audit failure for call_id=%s",
            request.call_id,
        )

        raise

    finally:
        # Record processing duration for this audit attempt.
        elapsed_ms = int((perf_counter() - start_time) * 1000)

        safe_record_metric("processing_time_ms_total", elapsed_ms)
        safe_record_metric("processing_time_samples")


# Submit an audit asynchronously through Redis.
@app.post("/audit/queue", status_code=202)
def queue_audit(request: CallAuditRequest):

    fingerprint, reservation = reserve_call_audit(request)

    status = reservation["status"]

    # Return cached result for an already completed audit.
    if status == "completed":
        return {
            "status": "completed",
            "call_id": request.call_id,
            "duplicate": True,
            "result": reservation.get("result"),
        }

    # Reject an audit that is already in progress.
    if status == "in_progress":
        raise HTTPException(
            status_code=409,
            detail="An audit for this call is already in progress.",
        )

    # Reject conflicting or unexpected reservation states.
    if status != "reserved":
        raise HTTPException(
            status_code=409,
            detail=reservation,
        )

    reservation_token = reservation["reservation_token"]

    try:
        # Atomically enqueue the audit with reservation ownership.
        accepted = enqueue_audit(
            call_id=request.call_id,
            payload=request.model_dump(mode="json"),
            fingerprint=fingerprint,
            reservation_token=reservation_token,
        )

        # Release the reservation if the queue is full.
        if not accepted:
            release_audit(
                request.call_id,
                fingerprint,
                reservation_token,
            )

            raise HTTPException(
                status_code=503,
                detail="Audit queue is full. Try again later.",
            )

        return {
            "status": "queued",
            "call_id": request.call_id,
            "duplicate": False,
        }

    except HTTPException:
        raise

    except Exception as error:
        # Release the reservation if enqueueing fails.
        release_audit(
            request.call_id,
            fingerprint,
            reservation_token,
        )

        logger.exception(
            "Failed to enqueue audit for call_id=%s",
            request.call_id,
        )

        raise HTTPException(
            status_code=503,
            detail=f"Could not enqueue audit: {str(error)}",
        )


# Retrieve the status and result of an audit.
@app.get("/audit/{call_id}")
def get_audit_status(call_id: str):

    record = get_audit_record(call_id)

    # Return 404 if the audit does not exist.
    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Audit record not found.",
        )

    # Return 202 while the audit is being processed.
    if record["status"] == "in_progress":
        return JSONResponse(
            status_code=202,
            content=record,
        )

    # Return the completed audit result.
    return record
