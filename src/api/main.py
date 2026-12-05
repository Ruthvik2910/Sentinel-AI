
# Import FastAPI to create the API application.
from fastapi import FastAPI, HTTPException

# Manage application startup and shutdown lifecycle.
from contextlib import asynccontextmanager

# Import threading utilities to maintain reservation ownership.
from threading import Event, Thread

# Import logging to record application errors.
import logging

# Import the policy registry validator.
from src.policies.policy_validator import validate_policy_registry

# Import centralized application settings.
from src.config import settings

# Import the Pydantic schema for incoming audit requests.
from src.api.schemas import CallAuditRequest

# Import ingestion and audit processing functions.
from src.ingestion.ingestion_service import (
    process_audit_request,
    reserve_call_audit,
)

from src.evaluation.audit_pipeline import run_audit

# Import reservation and persistence functions.
from src.database.idempotency import (
    reserve_audit,
    refresh_audit_heartbeat,
    save_audit_result,
    release_audit,
    HEARTBEAT_INTERVAL_SECONDS,
)

# Import monitoring metrics.
from src.monitoring.metrics import get_metrics


# Create a logger for API and heartbeat errors.
logger = logging.getLogger(__name__)


# Background worker that periodically refreshes reservation ownership.
def maintain_reservation_heartbeat(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
    stop_event: Event,
    ownership_lost: Event,
):
    # Continue refreshing until the audit finishes or ownership is lost.
    while not stop_event.wait(HEARTBEAT_INTERVAL_SECONDS):

        try:
            # Refresh only if this worker still owns the reservation.
            refreshed = refresh_audit_heartbeat(
                call_id,
                fingerprint,
                reservation_token,
            )

            # Stop if another worker has reclaimed the reservation.
            if not refreshed:
                ownership_lost.set()

                logger.warning(
                    "Reservation ownership lost for call_id=%s",
                    call_id,
                )

                return

        except Exception:
            # Fail closed if the heartbeat cannot verify ownership.
            ownership_lost.set()

            logger.exception(
                "Heartbeat failed for call_id=%s",
                call_id,
            )

            return


# Validate application policies before accepting audit requests.
@asynccontextmanager
async def lifespan(app: FastAPI):

    # Check whether all registered policies are valid.
    policy_errors = validate_policy_registry()

    # Stop application startup if any policy is invalid.
    if policy_errors:
        raise RuntimeError(
            "Invalid Sentinel AI policy configuration: "
            + "; ".join(policy_errors)
        )

    # Allow the application to start after successful validation.
    yield


# Create the main FastAPI application instance.
app = FastAPI(
    title=settings.APP_NAME,
    description="AI Voice Agent Safety and Invariant Verification Framework.",
    version="1.0.0",
    lifespan=lifespan,
)


# Root endpoint to confirm that the API is running.
@app.get("/")
def root():
    return {
        "message": "Welcome to Sentinel AI",
        "status": "running",
    }


# Health endpoint to check application availability.
@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
    }


# Monitoring endpoint for audit and queue metrics.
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


# Receive a voice-call audit request and execute the audit pipeline.
@app.post("/audit")
def submit_audit(request: CallAuditRequest):

    fingerprint, reservation = reserve_call_audit(request)

    # Reject reuse of a call ID with different request content.
    if reservation["status"] == "conflict":
        raise HTTPException(
            status_code=409,
            detail="This call_id has already been used with different request data.",
        )

    # Reject an identical request while its first audit is running.
    if reservation["status"] == "in_progress":
        raise HTTPException(
            status_code=409,
            detail="An audit for this call_id is already in progress. Retry later.",
            headers={"Retry-After": "1"},
        )

    # Return the saved result when an identical audit is already completed.
    if reservation["status"] == "completed":
        cached_result = reservation["result"].copy()

        # Identify this response as a duplicate request.
        cached_result["duplicate"] = True

        return cached_result

    # Capture the unique token identifying this worker's reservation.
    reservation_token = reservation["reservation_token"]

    # Create an event to stop the heartbeat when the audit finishes.
    heartbeat_stop = Event()

    # Track whether this worker loses reservation ownership.
    ownership_lost = Event()

    # Create a background thread to maintain reservation ownership.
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

    # Start refreshing the reservation before executing the audit.
    heartbeat_thread.start()

    try:

        # Execute deterministic and Gemini semantic evaluation.
        try:
            result = process_audit_request(
                request,
                audit_function=run_audit,
            )

        finally:
            # Stop the heartbeat when the audit pipeline finishes.
            heartbeat_stop.set()

            # Wait until the heartbeat thread has completely stopped.
            heartbeat_thread.join()

        # Do not continue if this worker lost reservation ownership.
        if ownership_lost.is_set():
            raise HTTPException(
                status_code=409,
                detail="Audit reservation ownership was lost. Retry the request.",
            )

        # Release the reservation if invariant verification fails.
        if result["status"] == "failed":
            release_audit(
                request.call_id,
                fingerprint,
                reservation_token,
            )

            raise HTTPException(
                status_code=500,
                detail={
                    "message": "Audit invariant verification failed",
                    "violations": result["invariant_violations"],
                },
            )

        # Release the reservation if semantic evaluation is incomplete.
        if result["status"] == "incomplete":
            release_audit(
                request.call_id,
                fingerprint,
                reservation_token,
            )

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

        # Construct the completed audit response.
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

        # Save the successful result only if this worker still owns the reservation.
        save_audit_result(
            request.call_id,
            fingerprint,
            reservation_token,
            response,
        )

        # Return the original audit result.
        return response

    # Preserve intentional HTTP errors without handling them twice.
    except HTTPException:
        raise

    # Release the reservation for unexpected application errors.
    except Exception:
        release_audit(
            request.call_id,
            fingerprint,
            reservation_token,
        )

        # Record the unexpected error for debugging.
        logger.exception(
            "Unexpected audit failure for call_id=%s",
            request.call_id,
        )

        # Allow FastAPI to handle the original exception.
        raise
