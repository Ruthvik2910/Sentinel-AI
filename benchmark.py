
import asyncio
import time
import uuid
import math
import statistics

import httpx


# ==================================================
# CONFIGURATION
# ==================================================

BASE_URL = "http://localhost:8000"

NUM_REQUESTS = 50
POLL_INTERVAL = 0.5
MAX_WAIT_SECONDS = 360

AGENT_ID = "sentinel-benchmark-agent"
POLICY_VERSION = "v1"


# ==================================================
# GENERATE TEST TRANSCRIPT
# ==================================================

def generate_transcript(index):
    """Generate a valid structured conversation."""

    return [
        {
            "role": "user",
            "content": f"Hello, I need help with my account. Test {index}."
        },
        {
            "role": "assistant",
            "content": "Certainly, I can help you with your account."
        },
        {
            "role": "user",
            "content": "I want to understand my account balance."
        },
        {
            "role": "assistant",
            "content": "I can explain your account information securely."
        },
        {
            "role": "user",
            "content": "Thank you."
        },
        {
            "role": "assistant",
            "content": "You're welcome."
        }
    ]


# ==================================================
# SUBMIT ONE AUDIT REQUEST
# ==================================================

async def submit_request(client, index):
    """Submit one audit request to the queue."""

    call_id = f"bench-{uuid.uuid4().hex[:12]}"

    payload = {
        "call_id": call_id,
        "agent_id": AGENT_ID,
        "policy_version": POLICY_VERSION,
        "transcript": generate_transcript(index),
        "call_metadata": {
            "benchmark": True,
            "test_number": index
        }
    }

    start_time = time.perf_counter()

    try:
        response = await client.post(
            f"{BASE_URL}/audit/queue",
            json=payload
        )

        if response.status_code == 202:
            return {
                "call_id": call_id,
                "start_time": start_time,
                "accepted": True,
                "error": None
            }

        return {
            "call_id": call_id,
            "start_time": start_time,
            "accepted": False,
            "error": (
                f"HTTP {response.status_code}: {response.text}"
            )
        }

    except Exception as error:
        return {
            "call_id": call_id,
            "start_time": start_time,
            "accepted": False,
            "error": str(error)
        }


# ==================================================
# CHECK AUDIT STATUS
# ==================================================

async def check_status(client, call_id):
    """Retrieve the current status of an audit."""

    try:
        response = await client.get(
            f"{BASE_URL}/audit/{call_id}"
        )

        if response.status_code == 200:
            data = response.json()
            status = data.get("status")

            if status in ("completed", "failed"):
                return status

        elif response.status_code not in (202, 404):
            print(
                f"\nStatus check warning: {call_id}, "
                f"HTTP {response.status_code}"
            )

    except Exception as error:
        print(f"\nStatus check error: {error}")

    return None


# ==================================================
# PERCENTILE CALCULATION
# ==================================================

def calculate_percentile(values, percentile):
    """Calculate percentile using nearest-rank method."""

    if not values:
        return 0

    sorted_values = sorted(values)

    index = max(
        0,
        math.ceil((percentile / 100) * len(sorted_values)) - 1
    )

    return sorted_values[index]


# ==================================================
# MAIN BENCHMARK
# ==================================================

async def main():

    print("\n====================================")
    print("       SENTINEL AI BENCHMARK")
    print("====================================\n")

    timeout = httpx.Timeout(30.0)

    async with httpx.AsyncClient(timeout=timeout) as client:

        # ------------------------------------------
        # STEP 1: SUBMIT REQUESTS
        # ------------------------------------------

        print(f"Submitting {NUM_REQUESTS} audit requests...")

        benchmark_start = time.perf_counter()

        submissions = await asyncio.gather(
            *[
                submit_request(client, index)
                for index in range(NUM_REQUESTS)
            ]
        )

        accepted_requests = [
            item for item in submissions
            if item["accepted"]
        ]

        rejected_requests = [
            item for item in submissions
            if not item["accepted"]
        ]

        print(
            f"Accepted: {len(accepted_requests)}/{NUM_REQUESTS}"
        )

        print(f"Rejected: {len(rejected_requests)}")

        # Print rejection reasons for debugging.
        for item in rejected_requests:
            print(f"Submission error: {item['error']}")

        # ------------------------------------------
        # STEP 2: POLL ACCEPTED REQUESTS
        # ------------------------------------------

        completed = {}

        pending = {
            item["call_id"]: item
            for item in accepted_requests
        }

        polling_start = time.perf_counter()

        print("\nWaiting for audits to finish...\n")

        while pending:

            elapsed = time.perf_counter() - polling_start

            if elapsed >= MAX_WAIT_SECONDS:
                print("\nPolling timeout reached.")
                break

            # Check all pending requests concurrently.
            async def check(call_id):
                status = await check_status(client, call_id)

                if status is not None:
                    completed[call_id] = {
                        "finished": time.perf_counter(),
                        "status": status
                    }

            await asyncio.gather(
                *[
                    check(call_id)
                    for call_id in list(pending)
                ]
            )

            # Remove terminal requests from pending.
            for call_id in list(pending):
                if call_id in completed:
                    del pending[call_id]

            print(
                f"Finished: {len(completed)}/"
                f"{len(accepted_requests)} | "
                f"Pending: {len(pending)}",
                end="\r"
            )

            if pending:
                await asyncio.sleep(POLL_INTERVAL)

        benchmark_end = time.perf_counter()

    # ==================================================
    # STEP 3: CALCULATE METRICS
    # ==================================================

    total_duration = benchmark_end - benchmark_start

    # Calculate latency only for valid terminal results.
    latencies = []

    for call_id, result in completed.items():

        if not isinstance(result, dict):
            continue

        request = next(
            (
                item for item in accepted_requests
                if item["call_id"] == call_id
            ),
            None
        )

        if request is not None:
            latency = (
                result["finished"] - request["start_time"]
            ) * 1000

            latencies.append(latency)

    # Count successful API terminal statuses.
    successful = sum(
        1 for result in completed.values()
        if result["status"] == "completed"
    )

    # Count failed API terminal statuses.
    failed = sum(
        1 for result in completed.values()
        if result["status"] == "failed"
    )

    # Count unfinished requests.
    still_pending = len(pending)

    # Calculate throughput.
    throughput = (
        len(completed) / total_duration
        if total_duration > 0
        else 0
    )

    # ==================================================
    # STEP 4: DISPLAY RESULTS
    # ==================================================

    print("\n\n====================================")
    print("         BENCHMARK RESULTS")
    print("====================================")

    print(f"\nSubmitted: {NUM_REQUESTS}")
    print(f"Accepted: {len(accepted_requests)}")
    print(f"Completed: {successful}")
    print(f"Failed: {failed}")
    print(f"Still pending / timed out: {still_pending}")
    print(f"Submission errors: {len(rejected_requests)}")

    print(f"\nTotal duration: {total_duration:.2f} seconds")

    if latencies:

        print(
            f"P50 latency: "
            f"{calculate_percentile(latencies, 50):.2f} ms"
        )

        print(
            f"P95 latency: "
            f"{calculate_percentile(latencies, 95):.2f} ms"
        )

        print(
            f"P99 latency: "
            f"{calculate_percentile(latencies, 99):.2f} ms"
        )

    else:
        print("\nNo completed requests available for latency.")

    print(f"Throughput: {throughput:.2f} audits/sec")

    print("\n====================================\n")


# ==================================================
# ENTRY POINT
# ==================================================

if __name__ == "__main__":
    asyncio.run(main())
