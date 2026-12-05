import json

from src.queue.redis_client import redis_client
from src.queue.audit_queue import (
    AUDIT_QUEUE_NAME,
    PROCESSING_QUEUE_NAME,
)

# Check both Redis queues.
for queue_name in [AUDIT_QUEUE_NAME, PROCESSING_QUEUE_NAME]:

    jobs = redis_client.lrange(queue_name, 0, -1)
    removed = 0

    for job in jobs:
        try:
            json.loads(job)
        except json.JSONDecodeError:
            redis_client.lrem(queue_name, 1, job)
            removed += 1

    print(f"{queue_name}: removed {removed} malformed jobs")