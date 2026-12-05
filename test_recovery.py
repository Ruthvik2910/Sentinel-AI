import json

from src.queue.audit_queue import (
    PROCESSING_QUEUE_NAME,
    AUDIT_QUEUE_NAME,
    recover_processing_jobs,
)
from src.queue.redis_client import redis_client

# Insert a simulated unfinished job.
job = {
    "call_id": "crash-test",
    "payload": {"transcript": []},
    "attempts": 0,
}

redis_client.rpush(PROCESSING_QUEUE_NAME, json.dumps(job))

# Recover unfinished jobs.
print("Recovered:", recover_processing_jobs())

# Check queue counts.
print("Pending:", redis_client.llen(AUDIT_QUEUE_NAME))
print("Processing:", redis_client.llen(PROCESSING_QUEUE_NAME))