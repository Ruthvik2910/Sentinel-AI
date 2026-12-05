# Import the ingestion service functions.
from src.ingestion.ingestion_service import (
    process_audit_request,
    reserve_call_audit,
)

# Import the request schema.
from src.api.schemas import CallAuditRequest


# Create a reusable sample audit request.
def create_request():
    return CallAuditRequest(
        call_id="CALL-001",
        agent_id="AGENT-001",
        policy_version="1.0",
        transcript=[
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "How can I help?"},
        ],
    )


# Verify that the ingestion service executes the audit function.
def test_process_audit_request():
    request = create_request()
    expected_result = {"status": "completed"}

    # Define a fake evaluator to avoid calling Gemini.
    def fake_audit(transcript, use_semantic):
        assert len(transcript) == 2
        assert use_semantic is True
        return expected_result

    # Execute the ingestion service.
    result = process_audit_request(request, audit_function=fake_audit)

    # Verify that the evaluator's result is returned.
    assert result == expected_result


# Verify that call reservation uses the correct request information.
def test_reserve_call_audit(monkeypatch):
    request = create_request()
    captured = {}

    # Replace fingerprint generation with a predictable result.
    def fake_fingerprint(request_data):
        captured["request_data"] = request_data
        return "test-fingerprint"

    # Replace database reservation to avoid modifying the real database.
    def fake_reserve(call_id, fingerprint):
        captured["call_id"] = call_id
        captured["fingerprint"] = fingerprint
        return {"status": "reserved"}

    # Patch the ingestion service dependencies.
    monkeypatch.setattr(
        "src.ingestion.ingestion_service.generate_request_fingerprint",
        fake_fingerprint,
    )
    monkeypatch.setattr(
        "src.ingestion.ingestion_service.reserve_audit",
        fake_reserve,
    )

    # Execute the reservation function.
    fingerprint, reservation = reserve_call_audit(request)

    # Verify the generated fingerprint and reservation.
    assert fingerprint == "test-fingerprint"
    assert reservation == {"status": "reserved"}

    # Verify that the correct call ID was reserved.
    assert captured["call_id"] == "CALL-001"
    assert captured["fingerprint"] == "test-fingerprint"

    # Verify that the request was converted to JSON-compatible data.
    assert captured["request_data"]["call_id"] == "CALL-001"