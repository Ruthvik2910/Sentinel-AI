# Sentinel AI – AI Voice Agent Safety & Invariant Verification

## 1. Problem Understanding

Autonomous voice agents can generate responses that violate safety policies, expose sensitive information, or provide misleading guidance. At scale, manually reviewing every interaction is inefficient and unreliable.

Sentinel AI addresses this challenge through an asynchronous auditing framework that evaluates voice-agent transcripts, identifies policy violations, and verifies critical operational invariants.

The system focuses on reliable auditing rather than controlling the voice agent itself.

## 2. Proposed Solution

Sentinel AI combines deterministic rule-based evaluation with AI-assisted semantic analysis.

The system accepts audit requests through FastAPI and places them into a Redis Streams queue. Independent workers retrieve jobs and execute the audit pipeline.

The evaluation process includes:

- Policy-based rule evaluation.
- Semantic evaluation for contextual safety analysis.
- Invariant verification.
- Audit result generation and evidence-oriented findings.
- Retry and failed-job handling.

LangGraph provides structured orchestration for the multi-stage audit workflow. Deterministic Python checks remain authoritative for critical safety conditions.

## 3. Architecture

**Processing flow:**

Voice Agent / Client → FastAPI → Redis Streams → Audit Worker → Audit Pipeline → Rule Engine and Semantic Evaluator → Invariant Verification → Audit Results.

The architecture separates ingestion from processing, allowing the API to accept requests without waiting for the complete audit operation.

Redis Streams provides message persistence during normal Redis operation, consumer groups, acknowledgements, and abandoned-job recovery.

Docker Compose coordinates the API, Redis, and worker services.

## 4. Invariants and Verification

The framework considers the following invariants:

1. **Audit Completeness:** Accepted jobs must be processed or explicitly accounted for through failure handling.
2. **Idempotency:** Duplicate requests should not result in unintended duplicate audit effects.
3. **Evidence Traceability:** Findings should retain references to the evidence supporting them.
4. **Policy Consistency:** Evaluations should follow defined policy rules.
5. **No Silent Failures:** Processing failures must be visible and handled.
6. **Concurrency Safety:** Multiple workers must not incorrectly acknowledge the same pending job.
7. **Bounded Processing:** Outstanding jobs are limited to prevent uncontrolled queue growth.

These invariants are addressed through dedicated verification logic, Redis operations, and automated tests.

## 5. Concurrency and Failure Handling

Redis Streams consumer groups distribute jobs among workers.

Atomic Redis Lua scripts are used for queue-capacity checks, enqueue operations, retry handling, and acknowledgement-related counter updates.

Failed jobs are retried up to a configured limit before being moved to a separate failed-job queue.

Workers periodically attempt to recover abandoned messages using Redis Stream pending-message recovery mechanisms.

Graceful shutdown handling allows workers to finish their current operation before exiting.

## 6. Scalability and Trade-offs

The architecture separates API ingestion and audit execution, allowing additional workers to be deployed independently.

For a target workload of 100,000 calls per day, the average arrival rate is approximately 1.16 calls per second. Actual capacity must also account for traffic bursts, semantic-model latency, and worker concurrency.

Redis Streams provides a lightweight asynchronous processing mechanism without introducing a more complex distributed messaging platform.

Semantic evaluation improves contextual understanding but introduces external API latency, cost, and availability dependencies. Therefore, deterministic rules remain important for predictable safety checks.

## 7. Testing and Validation

The current automated test suite contains 91 passing tests.

Docker Compose deployment has been verified with three running services:

- FastAPI application.
- Redis service.
- Audit worker.

An end-to-end queue test confirmed successful job ingestion, worker execution, audit completion, acknowledgement, and a return of the outstanding-job counter to zero.

Large-scale throughput, latency percentiles, and production-level reliability have not yet been established and require dedicated benchmarking.

## 8. Limitations and Future Work

Current implementation focuses on transcript-based auditing rather than direct audio processing.

Future work includes production-scale load testing, richer monitoring, persistent audit reporting, expanded adversarial datasets, and real-time audio transcription integration.

## 9. AI Assistance Disclosure

AI assistance was used during development for architecture exploration, code generation, debugging, and test improvement.

One important debugging issue occurred during Docker deployment: the worker attempted to recover abandoned jobs before the Redis consumer group existed. This caused a `NOGROUP` error and repeated container restarts. The issue was addressed by ensuring consumer-group creation before recovery.

All generated code and design decisions were reviewed and tested during implementation.