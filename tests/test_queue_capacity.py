from unittest.mock import Mock

import src.queue.audit_queue as audit_queue


def test_enqueue_rejects_job_when_queue_is_full(monkeypatch):
    mock_redis = Mock()
    mock_redis.eval.return_value = 0

    monkeypatch.setattr(audit_queue, "redis_client", mock_redis)

    accepted = audit_queue.enqueue_audit(
        call_id="capacity-test-001",
        payload={"transcript": []},
        fingerprint="test-fingerprint",
        reservation_token="test-token",
    )

    assert accepted is False
    mock_redis.eval.assert_called_once()


def test_enqueue_accepts_job_when_capacity_is_available(monkeypatch):
    mock_redis = Mock()
    mock_redis.eval.return_value = 1

    monkeypatch.setattr(audit_queue, "redis_client", mock_redis)

    accepted = audit_queue.enqueue_audit(
        call_id="capacity-test-002",
        payload={"transcript": []},
        fingerprint="test-fingerprint",
        reservation_token="test-token",
    )

    assert accepted is True
    mock_redis.eval.assert_called_once()