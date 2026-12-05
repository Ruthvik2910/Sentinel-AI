import json

from src.queue.audit_queue import (
    AUDIT_STREAM_NAME,
    AUDIT_GROUP_NAME,
    recover_abandoned_jobs,
)
from src.queue.redis_client import redis_client


# Simulate a job claimed by a crashed worker.
message_id = redis_client.xadd(
    AUDIT_STREAM_NAME,
    {
        "call_id": "crash-test-001",
        "payload": json.dumps({"transcript": []}),
        "attempts": "0",
    },
)

redis_client.xreadgroup(
    AUDIT_GROUP_NAME,
    "crashed-worker",
    {AUDIT_STREAM_NAME: ">"},
    count=1,
)

print("Simulated abandoned job:", message_id)

# Force the job to appear idle for recovery testing.
redis_client.xclaim(
    AUDIT_STREAM_NAME,
    AUDIT_GROUP_NAME,
    "recovery-test",
    min_idle_time=0,
    message_ids=[message_id],
)

recovered = recover_abandoned_jobs("recovery-test", min_idle_time=0)

print("Recovered jobs:", [job["call_id"] for job in recovered])

# Clean up the test message.
for job in recovered:
    redis_client.xack(
        AUDIT_STREAM_NAME,
        AUDIT_GROUP_NAME,
        job["_message_id"],
    )