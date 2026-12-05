import os
import redis

from src.queue.redis_client import redis_client
from src.queue.audit_queue import (
    OUTSTANDING_COUNT_KEY,
    AUDIT_STREAM_NAME,
    AUDIT_GROUP_NAME,
    FAILED_QUEUE_NAME,
)

METRICS_KEY = "sentinel:metrics"

# Keep monitoring writes isolated from the audit queue connection.
metrics_client = redis.Redis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    db=0,
    decode_responses=True,
    socket_connect_timeout=0.5,
    socket_timeout=0.5,
    retry_on_timeout=False,
)


def record_metric(name: str, amount: int = 1) -> None:
    """Increment a monitoring counter using a bounded connection."""
    metrics_client.hincrby(METRICS_KEY, name, amount)


def get_metrics() -> dict:
    """Return audit, queue, and processing-time metrics."""

    # Read counters from the dedicated metrics connection.
    counters = metrics_client.hgetall(METRICS_KEY)

    # Read queue-specific information from the queue connection.
    try:
        pending = redis_client.xpending(
            AUDIT_STREAM_NAME,
            AUDIT_GROUP_NAME,
        )
        pending_count = pending["pending"]
    except Exception:
        pending_count = 0

    total_processing_time = int(
        counters.get("processing_time_ms_total", 0)
    )
    processing_samples = int(
        counters.get("processing_time_samples", 0)
    )

    average_processing_time = (
        round(total_processing_time / processing_samples, 2)
        if processing_samples
        else 0
    )

    return {
        "total_accepted": int(counters.get("accepted", 0)),
        "total_completed": int(counters.get("completed", 0)),
        "total_failed": int(counters.get("failed", 0)),
        "outstanding_jobs": int(
            redis_client.get(OUTSTANDING_COUNT_KEY) or 0
        ),
        "pending_jobs": pending_count,
        "dead_letter_jobs": redis_client.llen(FAILED_QUEUE_NAME),
        "processing_time_samples": processing_samples,
        "average_processing_time_ms": average_processing_time,
    }