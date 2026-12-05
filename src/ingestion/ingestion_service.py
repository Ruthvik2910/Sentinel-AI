# Import the request schema.
from src.api.schemas import CallAuditRequest

# Import the audit pipeline.
from src.evaluation.audit_pipeline import run_audit

# Import request fingerprint generation and reservation handling.
from src.database.idempotency import (
    generate_request_fingerprint,
    reserve_audit,
)

def reserve_call_audit(request: CallAuditRequest):
    """Generate a request fingerprint and reserve its call ID."""

    # Convert the validated request into JSON-compatible data.
    request_data = request.model_dump(mode="json")

    # Generate a stable fingerprint for the request.
    fingerprint = generate_request_fingerprint(request_data)

    # Atomically reserve the call ID.
    reservation = reserve_audit(request.call_id, fingerprint)

    # Return both values to the API layer.
    return fingerprint, reservation

def process_audit_request(
    request: CallAuditRequest,
    audit_function=None,
):
    """Validate and execute a voice-call audit."""

    # Use the supplied audit function or the default pipeline.
    evaluator = audit_function or run_audit

    # Execute deterministic and semantic evaluation.
    result = evaluator(
        request.transcript,
        use_semantic=True,
    )

    # Return the evaluation result to the API layer.
    return result