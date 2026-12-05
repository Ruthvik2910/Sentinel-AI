
import json

from src.queue.redis_client import redis_client


# Redis Stream configuration.
AUDIT_STREAM_NAME = "sentinel:audit:stream"
AUDIT_GROUP_NAME = "sentinel:audit:workers"
OUTSTANDING_COUNT_KEY = "sentinel:audit:outstanding"
FAILED_QUEUE_NAME = "sentinel:audit:failed"
METRICS_KEY = "sentinel:metrics"

# Maximum number of outstanding audit jobs.
MAX_PENDING_JOBS = 10_000


def ensure_consumer_group() -> None:
    """Create the Redis consumer group if it doesn't exist."""
    try:
        redis_client.xgroup_create(
            name=AUDIT_STREAM_NAME,
            groupname=AUDIT_GROUP_NAME,
            id="0",
            mkstream=True,
        )
    except Exception as error:
        if "BUSYGROUP" not in str(error):
            raise


def enqueue_audit(
    call_id: str,
    payload: dict,
    fingerprint: str,
    reservation_token: str,
) -> bool:
    """Atomically enqueue an audit with its reservation ownership."""
    result = redis_client.eval(
        """
        local count = tonumber(redis.call("GET", KEYS[2]) or "0")

        if count >= tonumber(ARGV[1]) then
            return 0
        end

        redis.call(
            "XADD", KEYS[1], "*",
            "call_id", ARGV[2],
            "payload", ARGV[3],
            "fingerprint", ARGV[4],
            "reservation_token", ARGV[5],
            "attempts", "0"
        )

        redis.call("INCR", KEYS[2])
        redis.call("HINCRBY", KEYS[3], "accepted", 1)

        return 1
        """,
        3,
        AUDIT_STREAM_NAME,
        OUTSTANDING_COUNT_KEY,
        METRICS_KEY,
        MAX_PENDING_JOBS,
        call_id,
        json.dumps(payload),
        fingerprint,
        reservation_token,
    )

    return result == 1


def _decode_job(message_id: str, data: dict) -> dict:
    """Convert a Redis Stream message into an audit job."""
    return {
        "call_id": data["call_id"],
        "payload": json.loads(data["payload"]),
        "fingerprint": data.get("fingerprint", ""),
        "reservation_token": data.get("reservation_token", ""),
        "attempts": int(data.get("attempts", 0)),
        "_message_id": message_id,
    }


def dequeue_audit(
    consumer_name: str,
    timeout: int = 5000,
) -> dict | None:
    """Retrieve a new job using a Redis Stream consumer group."""
    messages = redis_client.xreadgroup(
        AUDIT_GROUP_NAME,
        consumer_name,
        {AUDIT_STREAM_NAME: ">"},
        count=1,
        block=timeout,
    )

    if not messages:
        return None

    _, entries = messages[0]
    message_id, data = entries[0]

    return _decode_job(message_id, data)


def acknowledge_audit(job: dict) -> None:
    """Acknowledge a completed job and update metrics once."""
    redis_client.eval(
        """
        local acked = redis.call(
            "XACK", KEYS[1], ARGV[1], ARGV[2]
        )

        if acked == 1 then
            local count = tonumber(redis.call("GET", KEYS[2]) or "0")

            if count > 0 then
                redis.call("DECR", KEYS[2])
            end

            redis.call("HINCRBY", KEYS[3], "completed", 1)
        end

        return acked
        """,
        3,
        AUDIT_STREAM_NAME,
        OUTSTANDING_COUNT_KEY,
        METRICS_KEY,
        AUDIT_GROUP_NAME,
        job["_message_id"],
    )


def retry_audit(job: dict, max_retries: int = 3) -> None:
    """Atomically retry a job or move it to the failed queue."""
    attempts = job["attempts"] + 1

    failed_payload = json.dumps({
        "call_id": job["call_id"],
        "payload": job["payload"],
        "fingerprint": job.get("fingerprint", ""),
        "reservation_token": job.get("reservation_token", ""),
        "attempts": attempts,
    })

    redis_client.eval(
        """
        -- Confirm that the original message is still pending.
        local pending = redis.call(
            "XPENDING",
            KEYS[1],
            ARGV[4],
            ARGV[5],
            ARGV[5],
            1
        )

        if #pending == 0 then
            return 0
        end

        local attempts = tonumber(ARGV[1])
        local max_retries = tonumber(ARGV[2])

        if attempts >= max_retries then
            -- Move permanently failed jobs to the failed queue.
            redis.call("RPUSH", KEYS[3], ARGV[3])

            -- Acknowledge the original message.
            local acked = redis.call(
                "XACK", KEYS[1], ARGV[4], ARGV[5]
            )

            -- Decrement outstanding count and update metrics once.
            if acked == 1 then
                local count = tonumber(
                    redis.call("GET", KEYS[2]) or "0"
                )

                if count > 0 then
                    redis.call("DECR", KEYS[2])
                end

                redis.call("HINCRBY", KEYS[4], "failed", 1)
            end
        else
            -- Create the retry entry before acknowledging the original.
            redis.call(
                "XADD", KEYS[1], "*",
                "call_id", ARGV[6],
                "payload", ARGV[7],
                "fingerprint", ARGV[8],
                "reservation_token", ARGV[9],
                "attempts", tostring(attempts)
            )

            redis.call(
                "XACK", KEYS[1], ARGV[4], ARGV[5]
            )

            -- Outstanding count stays unchanged during a retry.
        end

        return 1
        """,
        4,
        AUDIT_STREAM_NAME,
        OUTSTANDING_COUNT_KEY,
        FAILED_QUEUE_NAME,
        METRICS_KEY,
        attempts,
        max_retries,
        failed_payload,
        AUDIT_GROUP_NAME,
        job["_message_id"],
        job["call_id"],
        json.dumps(job["payload"]),
        job.get("fingerprint", ""),
        job.get("reservation_token", ""),
    )


def recover_abandoned_jobs(
    consumer_name: str,
    min_idle_time: int = 60_000,
) -> list[dict]:
    """Claim jobs abandoned by inactive workers."""
    next_id = "0-0"
    recovered_jobs = []

    while True:
        next_id, messages, _ = redis_client.xautoclaim(
            AUDIT_STREAM_NAME,
            AUDIT_GROUP_NAME,
            consumer_name,
            min_idle_time,
            next_id,
            count=10,
        )

        for message_id, data in messages:
            recovered_jobs.append(_decode_job(message_id, data))

        if next_id == "0-0":
            break

    return recovered_jobs
