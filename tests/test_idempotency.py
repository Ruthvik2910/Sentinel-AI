# Import tools for running multiple threads simultaneously.
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
# Import the idempotency functions being tested.
from src.database.idempotency import (
    generate_request_fingerprint,
    reserve_audit,
    save_audit_result,
    release_audit,
    clear_audit_storage,
    refresh_audit_heartbeat,
)
from src.database.idempotency import get_connection


# Reset shared storage before each test.
def setup_function():
    clear_audit_storage()


# Verify that equivalent requests produce identical fingerprints.
def test_identical_requests_generate_same_fingerprint():
    request_one = {"call_id": "CALL-001", "agent_id": "AGENT-001"}
    request_two = {"agent_id": "AGENT-001", "call_id": "CALL-001"}

    assert generate_request_fingerprint(request_one) == (
        generate_request_fingerprint(request_two)
    )


# Verify that different requests produce different fingerprints.
def test_different_requests_generate_different_fingerprints():
    request_one = {"call_id": "CALL-001"}
    request_two = {"call_id": "CALL-002"}

    assert generate_request_fingerprint(request_one) != (
        generate_request_fingerprint(request_two)
    )


def test_first_request_reserves_call_id():
    result = reserve_audit("CALL-001", "fingerprint-001")

    # Verify that the reservation was successfully created.
    assert result["status"] == "reserved"

    # Verify that the reservation has a unique ownership token.
    assert isinstance(result["reservation_token"], str)
    assert len(result["reservation_token"]) > 0


# Verify that an identical request cannot reserve an ID twice.
def test_duplicate_request_is_marked_in_progress():
    reserve_audit("CALL-001", "fingerprint-001")

    result = reserve_audit("CALL-001", "fingerprint-001")

    assert result == {"status": "in_progress"}


# Verify that a different request cannot reuse an existing call ID.
def test_different_request_with_same_call_id_is_conflict():
    reserve_audit("CALL-001", "original-fingerprint")

    result = reserve_audit("CALL-001", "different-fingerprint")

    assert result == {"status": "conflict"}


# Verify that a completed audit is returned for an identical duplicate.
def test_completed_request_returns_cached_result():
    fingerprint = "fingerprint-001"
    audit_result = {
        "status": "completed",
        "total_findings": 0,
        "findings": [],
    }

    reservation = reserve_audit("CALL-001", fingerprint)

    save_audit_result(
        "CALL-001",
        fingerprint,
        reservation["reservation_token"],
        audit_result,
    )

    result = reserve_audit("CALL-001", fingerprint)

    assert result == {
        "status": "completed",
        "result": audit_result,
    }


def test_released_reservation_can_be_retried():
    fingerprint = "fingerprint-001"

    # Create the first reservation.
    first_result = reserve_audit("CALL-001", fingerprint)

    # Release the first reservation.
    release_audit(
        "CALL-001",
        fingerprint,
        first_result["reservation_token"],
    )

    # Reserve the same call again.
    second_result = reserve_audit("CALL-001", fingerprint)

    # Verify that the reservation can be created again.
    assert second_result["status"] == "reserved"

    # Verify that the new reservation receives a different token.
    assert (
        first_result["reservation_token"]
        != second_result["reservation_token"]
    )

# Verify that modifying a cached result does not change stored data.
def test_cached_result_is_independent_copy():
    fingerprint = "fingerprint-001"
    audit_result = {"status": "completed", "findings": []}

    reservation = reserve_audit("CALL-001", fingerprint)

    save_audit_result(
        "CALL-001",
        fingerprint,
        reservation["reservation_token"],
        audit_result,
    )
    first_result = reserve_audit("CALL-001", fingerprint)
    first_result["result"]["status"] = "modified"

    second_result = reserve_audit("CALL-001", fingerprint)

    assert second_result["result"]["status"] == "completed"


# Verify that releasing a completed audit does not delete it.
def test_release_does_not_delete_completed_audit():
    fingerprint = "fingerprint-001"

    # Create a reservation.
    reservation = reserve_audit("CALL-001", fingerprint)

    # Save the completed result using the ownership token.
    save_audit_result(
        "CALL-001",
        fingerprint,
        reservation["reservation_token"],
        {"status": "completed"},
    )

    # Attempt to release the already completed reservation.
    release_audit(
        "CALL-001",
        fingerprint,
        reservation["reservation_token"],
    )

    # Verify that the completed result still exists.
    result = reserve_audit("CALL-001", fingerprint)

    assert result["status"] == "completed"
# Verify that simultaneous requests cannot reserve the same call ID twice.
def test_concurrent_requests_allow_only_one_reservation():
    number_of_threads = 20

    # Create a barrier so all threads begin the reservation together.
    start_barrier = Barrier(number_of_threads)

    # Each thread attempts to reserve the same call ID.
    def attempt_reservation():
        start_barrier.wait()

        return reserve_audit(
            "CALL-CONCURRENT-001",
            "fingerprint-001",
        )

    # Run all 20 reservation attempts concurrently.
    with ThreadPoolExecutor(max_workers=number_of_threads) as executor:
        results = list(
            executor.map(
                lambda _: attempt_reservation(),
                range(number_of_threads),
            )
        )

    # Count how many threads successfully reserved the call ID.
    reserved_count = sum(
        result["status"] == "reserved"
        for result in results
    )

    # Count how many threads found the reservation already in progress.
    in_progress_count = sum(
        result["status"] == "in_progress"
        for result in results
    )

    # Exactly one thread must reserve the call ID.
    assert reserved_count == 1

    # All remaining threads must see the existing reservation.
    assert in_progress_count == number_of_threads - 1
def test_completed_audit_survives_connection_reopening():
    # Use a unique call ID for this persistence test.
    call_id = "CALL-PERSISTENCE-001"

    # Define the request fingerprint.
    fingerprint = "persistence-fingerprint-001"

    # Define a sample completed audit result.
    expected_result = {
        "status": "completed",
        "total_findings": 1,
        "findings": [],
    }

    # Reserve the call ID before saving the result.
    reservation = reserve_audit(call_id, fingerprint)

    # Confirm that the reservation was successful.
    assert reservation["status"] == "reserved"

    # Save the completed audit result to SQLite.
    save_audit_result(
        call_id,
        fingerprint,
        reservation["reservation_token"],
        expected_result,
    )

    # Open and close a separate database connection.
    with get_connection() as connection:
        record = connection.execute(
            "SELECT call_id FROM audit_records WHERE call_id = ?",
            (call_id,),
        ).fetchone()

        # Confirm that the database record exists.
        assert record is not None

    # Reserve the same request again after the connection has closed.
    cached_result = reserve_audit(call_id, fingerprint)

    # Confirm that SQLite returned the previously saved result.
    assert cached_result["status"] == "completed"
    assert cached_result["result"] == expected_result

# Verify that saving a result fails when no reservation exists.
def test_save_audit_result_fails_without_reservation():

    import pytest

    # Attempt to save a result without a valid reservation.
    with pytest.raises(RuntimeError, match="could not be persisted"):
        save_audit_result(
            "missing-call",
            "fake-fingerprint",
            "fake-reservation-token",
            {"status": "completed"},
        )
# Verify that only the worker owning a reservation can refresh its heartbeat.
def test_heartbeat_requires_valid_reservation_token():
    fingerprint = "fingerprint-heartbeat-001"

    # Create a reservation for the first worker.
    reservation = reserve_audit("CALL-HEARTBEAT-001", fingerprint)

    # Retrieve the ownership token.
    valid_token = reservation["reservation_token"]

    # The correct worker must successfully refresh its reservation.
    assert refresh_audit_heartbeat(
        "CALL-HEARTBEAT-001",
        fingerprint,
        valid_token,
    ) is True

    # A worker with an incorrect token must not refresh the reservation.
    assert refresh_audit_heartbeat(
        "CALL-HEARTBEAT-001",
        fingerprint,
        "incorrect-token",
    ) is False
# Verify that an expired reservation can be reclaimed by another worker.
def test_expired_reservation_can_be_reclaimed(monkeypatch):
    import src.database.idempotency as idempotency

    fingerprint = "fingerprint-expiry-001"

    # Set the lease to zero so the reservation expires immediately.
    monkeypatch.setattr(idempotency, "RESERVATION_LEASE_SECONDS", 0)

    # Worker A creates the initial reservation.
    worker_a = reserve_audit("CALL-EXPIRY-001", fingerprint)

    # Worker B attempts to reserve the same call.
    worker_b = reserve_audit("CALL-EXPIRY-001", fingerprint)

    # Worker B must successfully reclaim the expired reservation.
    assert worker_b["status"] == "reserved"

    # Worker B must receive a different ownership token.
    assert (
        worker_a["reservation_token"]
        != worker_b["reservation_token"]
    )
# Verify that an old worker cannot interfere with a reclaimed reservation.
def test_stale_worker_cannot_modify_reclaimed_reservation(monkeypatch):
    import pytest
    import src.database.idempotency as idempotency

    fingerprint = "fingerprint-stale-001"
    call_id = "CALL-STALE-001"

    # Expire reservations immediately for this test.
    monkeypatch.setattr(idempotency, "RESERVATION_LEASE_SECONDS", 0)

    # Worker A creates the initial reservation.
    worker_a = reserve_audit(call_id, fingerprint)
    token_a = worker_a["reservation_token"]

    # Worker B reclaims the expired reservation.
    worker_b = reserve_audit(call_id, fingerprint)
    token_b = worker_b["reservation_token"]

    # Restore a normal lease after Worker B reclaims the reservation.
    monkeypatch.setattr(idempotency, "RESERVATION_LEASE_SECONDS", 60)

    # Confirm that ownership has changed.
    assert token_a != token_b

    # Worker A must not refresh Worker B's reservation.
    assert refresh_audit_heartbeat(
        call_id, fingerprint, token_a
    ) is False

    # Worker A must not save a result using its expired token.
    with pytest.raises(RuntimeError, match="could not be persisted"):
        save_audit_result(
            call_id,
            fingerprint,
            token_a,
            {"status": "completed"},
        )

    # Worker A must not release Worker B's reservation.
    release_audit(call_id, fingerprint, token_a)

    # Worker B's reservation must remain active.
    result = reserve_audit(call_id, fingerprint)
    assert result["status"] == "in_progress"