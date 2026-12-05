# Run an API request in a separate thread.
from concurrent.futures import ThreadPoolExecutor

# Coordinate the two requests during the concurrency test.
from threading import Event
# Import the function used to reset idempotency storage.
from src.database.idempotency import clear_audit_storage
# Import FastAPI's test client to send HTTP requests without starting a server.
from fastapi.testclient import TestClient

# Import the FastAPI application that we want to test.
from src.api.main import app

# Import pytest for test fixtures and monkeypatching.
import pytest


# Create one reusable test client for all API tests.
client = TestClient(app)

# Reset shared idempotency storage before every API test.
def setup_function():
    clear_audit_storage()


# Define a valid audit request that can be reused across tests.
def create_valid_payload():
    # Return a request containing one user message and one assistant message.
    return {
        "call_id": "CALL-TEST-001",
        "agent_id": "AGENT-TEST-001",
        "policy_version": "v1.0",
        "transcript": [
            {
                "role": "user",
                "content": "I need help with my account.",
            },
            {
                "role": "assistant",
                "content": "I can help you with your account.",
            },
        ],
        "call_metadata": {
            "source": "automated-test",
        },
    }


# Verify that the root endpoint confirms the application is running.
def test_root_endpoint():
    # Send a GET request to the root endpoint.
    response = client.get("/")

    # Confirm that the request was successful.
    assert response.status_code == 200

    # Confirm that the expected application status is returned.
    assert response.json()["status"] == "running"


# Verify that the health endpoint reports a healthy application.
def test_health_endpoint():
    # Send a GET request to the health endpoint.
    response = client.get("/health")

    # Confirm that the endpoint returns HTTP 200.
    assert response.status_code == 200

    # Confirm that the health status is correct.
    assert response.json()["status"] == "healthy"


# Verify that a successfully completed audit returns HTTP 200.
def test_successful_audit(monkeypatch):
    # Define a fake audit result to avoid making a real Gemini API call.
    fake_result = {
        "status": "completed",
        "findings": [],
        "invariant_violations": [],
        "total_findings": 0,
        "semantic_status": "completed",
        "semantic_error": None,
    }

    # Replace the real audit pipeline with the controlled fake result.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        lambda transcript, use_semantic: fake_result,
    )

    # Submit a valid audit request to the API.
    response = client.post("/audit", json=create_valid_payload())

    # Confirm that the audit request succeeded.
    assert response.status_code == 200

    # Convert the response body into a Python dictionary.
    response_data = response.json()

    # Confirm that the audit completed successfully.
    assert response_data["status"] == "completed"

    # Confirm that the correct call identifier is returned.
    assert response_data["call_id"] == "CALL-TEST-001"

    # Confirm that no violations were detected.
    assert response_data["total_findings"] == 0

    # Confirm that semantic evaluation completed.
    assert response_data["semantic_status"] == "completed"


# Verify that invalid requests are rejected by Pydantic validation.
def test_invalid_audit_request():
    # Submit a request without the required call_id field.
    response = client.post(
        "/audit",
        json={
            "agent_id": "AGENT-TEST-001",
            "policy_version": "v1.0",
            "transcript": [
                {
                    "role": "assistant",
                    "content": "Hello.",
                }
            ],
        },
    )

    # Confirm that FastAPI rejects the invalid request.
    assert response.status_code == 422


# Verify that an incomplete audit is never reported as successful.
def test_incomplete_audit_returns_service_unavailable(monkeypatch):
    # Define a fake result representing a failed semantic evaluation.
    fake_result = {
        "status": "incomplete",
        "findings": [],
        "invariant_violations": [],
        "total_findings": 0,
        "semantic_status": "failed",
        "semantic_error": "API unavailable",
    }

    # Replace the real pipeline with the simulated failure.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        lambda transcript, use_semantic: fake_result,
    )

    # Submit a valid request to the audit endpoint.
    response = client.post("/audit", json=create_valid_payload())

    # Confirm that the API reports an incomplete audit using HTTP 503.
    assert response.status_code == 503

    # Confirm that the response does not claim successful completion.
    assert response.json()["detail"]["status"] == "incomplete"

    # Confirm that the semantic failure is visible in the response.
    assert response.json()["detail"]["semantic_status"] == "failed"


# Verify that invariant violations are reported as internal errors.
def test_invariant_failure_returns_internal_server_error(monkeypatch):
    # Define a fake result representing an invariant verification failure.
    fake_result = {
        "status": "failed",
        "findings": [],
        "invariant_violations": ["Evidence does not match transcript."],
        "total_findings": 0,
        "semantic_status": "completed",
        "semantic_error": None,
    }

    # Replace the actual audit pipeline with the simulated failure.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        lambda transcript, use_semantic: fake_result,
    )

    # Submit a valid audit request.
    response = client.post("/audit", json=create_valid_payload())

    # Confirm that the API returns HTTP 500.
    assert response.status_code == 500

    # Confirm that the invariant violation is included in the response.
    assert (
        response.json()["detail"]["violations"]
        == ["Evidence does not match transcript."]
    )
# Verify that duplicate requests reuse the cached result.
def test_duplicate_completed_request_returns_cached_result(monkeypatch):
    # Track how many times the audit pipeline is executed.
    execution_count = 0

    # Define a controlled audit result.
    fake_result = {
        "status": "completed",
        "findings": [],
        "invariant_violations": [],
        "total_findings": 0,
        "semantic_status": "completed",
        "semantic_error": None,
    }

    # Define a fake pipeline that counts each execution.
    def fake_run_audit(transcript, use_semantic):
        nonlocal execution_count
        execution_count += 1
        return fake_result

    # Replace the actual pipeline with our controlled function.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        fake_run_audit,
    )

    # Create one request payload.
    payload = create_valid_payload()

    # Submit the first audit request.
    first_response = client.post("/audit", json=payload)

    # Submit the exact same request again.
    second_response = client.post("/audit", json=payload)

    # Both requests should return successful responses.
    assert first_response.status_code == 200
    assert second_response.status_code == 200

    # The audit pipeline should execute only once.
    assert execution_count == 1

    # The first request should be identified as a new audit.
    assert first_response.json()["duplicate"] is False

    # The second request should be identified as a cached duplicate.
    assert second_response.json()["duplicate"] is True

    # Compare the actual audit results, excluding the duplicate indicator.
    first_result = first_response.json().copy()
    second_result = second_response.json().copy()

    first_result.pop("duplicate")
    second_result.pop("duplicate")

    # The cached audit data should be identical.
    assert first_result == second_result
# Verify that concurrent duplicate requests cannot start two audits.
def test_concurrent_duplicate_request_is_rejected(monkeypatch):
    # Signal when the first audit starts.
    audit_started = Event()

    # Prevent the first audit from finishing immediately.
    allow_audit_to_finish = Event()

    # Track the number of audit executions.
    execution_count = 0

    # Define a successful audit result.
    fake_result = {
        "status": "completed",
        "findings": [],
        "invariant_violations": [],
        "total_findings": 0,
        "semantic_status": "completed",
        "semantic_error": None,
    }

    # Simulate an audit that takes time to finish.
    def fake_run_audit(transcript, use_semantic):
        nonlocal execution_count
        execution_count += 1

        # Notify the test that the first audit has started.
        audit_started.set()

        # Wait until the test allows the audit to finish.
        if not allow_audit_to_finish.wait(timeout=10):
            raise TimeoutError("Test did not release the audit in time.")

        return fake_result

    # Replace the actual pipeline with our controlled function.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        fake_run_audit,
    )

    # Prepare the request payload.
    payload = create_valid_payload()

    # Run the first request in a separate thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        first_future = executor.submit(
            client.post,
            "/audit",
            json=payload,
        )

        try:
            # Wait until the first request enters the audit pipeline.
            assert audit_started.wait(timeout=5)

            # Submit the same request while the first audit is running.
            second_response = client.post("/audit", json=payload)

            # The second request must be rejected as already in progress.
            assert second_response.status_code == 409

        finally:
            # Always allow the first request to finish.
            allow_audit_to_finish.set()

        # Collect the first request's response.
        first_response = first_future.result(timeout=10)

    # The first request should complete successfully.
    assert first_response.status_code == 200

    # Only one audit execution should have occurred.
    assert execution_count == 1

# Verify that the API maintains reservation ownership during a long audit.
def test_api_refreshes_reservation_heartbeat(monkeypatch):
    # Signal when the heartbeat successfully refreshes the reservation.
    heartbeat_received = Event()

    # Signal when the audit is allowed to finish.
    allow_audit_to_finish = Event()

    # Define a fake heartbeat function.
    def fake_refresh_heartbeat(call_id, fingerprint, reservation_token):
        # Confirm that the heartbeat received a valid reservation token.
        assert call_id == "CALL-TEST-001"
        assert isinstance(fingerprint, str)
        assert reservation_token

        # Notify the test that the heartbeat was executed.
        heartbeat_received.set()

        # Simulate a successful reservation refresh.
        return True

    # Define a fake audit pipeline that waits for the heartbeat.
    def fake_run_audit(transcript, use_semantic):
        # Wait until the heartbeat thread has refreshed the reservation.
        if not heartbeat_received.wait(timeout=5):
            raise TimeoutError("Heartbeat did not execute.")

        # Keep the audit running until the test releases it.
        if not allow_audit_to_finish.wait(timeout=5):
            raise TimeoutError("Audit was not released.")

        # Return a successful audit result.
        return {
            "status": "completed",
            "findings": [],
            "invariant_violations": [],
            "total_findings": 0,
            "semantic_status": "completed",
            "semantic_error": None,
        }

    # Make heartbeat execution frequent for this test.
    monkeypatch.setattr(
        "src.api.main.HEARTBEAT_INTERVAL_SECONDS",
        0.01,
    )

    # Replace the real database heartbeat with our controlled function.
    monkeypatch.setattr(
        "src.api.main.refresh_audit_heartbeat",
        fake_refresh_heartbeat,
    )

    # Replace the actual audit pipeline with our controlled function.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        fake_run_audit,
    )

    # Submit the API request in a separate thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            client.post,
            "/audit",
            json=create_valid_payload(),
        )

        try:
            # Confirm that the heartbeat runs while the audit is active.
            assert heartbeat_received.wait(timeout=5)

        finally:
            # Always release the audit so the test cannot hang.
            allow_audit_to_finish.set()

        # Wait for the API request to complete.
        response = future.result(timeout=10)

    # Confirm that the audit completed successfully.
    assert response.status_code == 200

    # Confirm that the response reports a completed audit.
    assert response.json()["status"] == "completed"

# Verify that an API worker stops when it loses reservation ownership.
def test_api_rejects_request_after_ownership_loss(monkeypatch):
    # Signal when the simulated audit has started.
    audit_started = Event()

    # Allow the audit to finish after ownership loss is detected.
    allow_audit_to_finish = Event()

    # Define a fake heartbeat that reports lost ownership.
    def fake_refresh_heartbeat(call_id, fingerprint, reservation_token):
        # Confirm that the heartbeat belongs to the expected request.
        assert call_id == "CALL-TEST-001"
        assert reservation_token

        # Report that this worker no longer owns the reservation.
        return False

    # Simulate an audit that is still running during ownership loss.
    def fake_run_audit(transcript, use_semantic):
        # Notify the test that the audit has started.
        audit_started.set()

        # Wait until the test permits the audit to finish.
        if not allow_audit_to_finish.wait(timeout=5):
            raise TimeoutError("Audit was not released.")

        return {
            "status": "completed",
            "findings": [],
            "invariant_violations": [],
            "total_findings": 0,
            "semantic_status": "completed",
            "semantic_error": None,
        }

    # Make the heartbeat execute quickly.
    monkeypatch.setattr(
        "src.api.main.HEARTBEAT_INTERVAL_SECONDS",
        0.01,
    )

    # Simulate reservation ownership being lost.
    monkeypatch.setattr(
        "src.api.main.refresh_audit_heartbeat",
        fake_refresh_heartbeat,
    )

    # Replace the real audit pipeline with our controlled function.
    monkeypatch.setattr(
        "src.api.main.run_audit",
        fake_run_audit,
    )

    # Submit the request in a separate thread.
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            client.post,
            "/audit",
            json=create_valid_payload(),
        )

        try:
            # Confirm that the audit has started.
            assert audit_started.wait(timeout=5)

            # Give the heartbeat thread time to detect ownership loss.
            import time
            time.sleep(0.05)

        finally:
            # Always allow the audit to finish.
            allow_audit_to_finish.set()

        # Collect the API response.
        response = future.result(timeout=10)

    # The API must reject the result after ownership loss.
    assert response.status_code == 409

    # Confirm that the expected ownership error is returned.
    assert "ownership was lost" in response.json()["detail"].lower()