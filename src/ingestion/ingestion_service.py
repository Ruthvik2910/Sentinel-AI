# Import the request schema.
from src.api.schemas import CallAuditRequest

# Import the audit pipeline.
from src.evaluation.audit_pipeline import run_audit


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