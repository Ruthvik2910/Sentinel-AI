# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Polu Ruthvik Reddy  
**Institution & Roll Identifier:** VIT-AP University | 23BCE7260  
**GitHub Repository:** https://github.com/Ruthvik2910/Sentinel-AI  
**Target Commit Hash:** `3c17b94`

## 1. Problem Definition

Autonomous voice agents handle large volumes of conversations, creating challenges in maintaining policy compliance, safety, and reliability. Sentinel AI provides an automated framework to audit voice-agent transcripts, detect policy violations, identify safety risks, and verify system invariants. The architecture targets the challenge workload of 100,000 daily calls.

## 2. Solution Approach with Use Case

A client submits a voice-agent transcript containing conversation messages and metadata. Sentinel AI validates the request, assigns an audit reservation, and processes it through the audit pipeline.

The framework combines deterministic rule-based checks with Gemini-powered semantic evaluation to identify policy violations and contextual safety issues. Audit results are stored and made available through an API.

Key design decisions:
- Redis Streams separates request ingestion from background processing.
- Deterministic rules handle critical policy checks, while semantic evaluation handles contextual cases.
- SQLite provides persistent audit and idempotency records.
- Retry and recovery mechanisms improve reliability.

## 3. User Interface Design

The project exposes REST APIs with interactive Swagger documentation through FastAPI at `/docs`. Users can submit audit requests, monitor asynchronous processing, and retrieve audit results. A dedicated graphical dashboard is not currently implemented.

## 4. System Architecture & Technical Approach

**Technology stack:** Python 3.13, FastAPI, Redis Streams, SQLite, LangGraph, Google Gemini, Pydantic, Docker, and Pytest.

The architecture consists of:
1. FastAPI ingestion layer for request validation and reservation.
2. Redis Streams for bounded asynchronous job processing.
3. Background workers for audit execution.
4. LangGraph-orchestrated audit workflow.
5. Deterministic rule engine and Gemini semantic evaluator.
6. SQLite persistence for audit results and idempotency information.

Request fingerprints and reservation tokens protect against duplicate processing. Consumer groups, retries, failed-job handling, and abandoned-job recovery support queue reliability.

At 100,000 calls per day, the average arrival rate is approximately 1.16 calls per second. This is a workload design reference, not a measured capacity claim.

## 5. Invariants, Concurrency & Edge Conditions

The system is designed around the following invariants:
- Idempotent handling of repeated audit requests.
- Audit-result persistence before queue acknowledgement.
- Evidence traceability for audit findings.
- Bounded outstanding queue capacity.
- Reservation ownership and heartbeat validation.
- Recovery of abandoned pending jobs.
- Explicit handling of failed and incomplete requests.

Testing covers request validation, duplicate requests, concurrent submissions, reservation handling, and queue-related behavior.

## 6. Empirical Benchmarks & Performance Metrics

The current automated test suite reports **91 passed, 2 warnings**.

The asynchronous pipeline was manually verified using Docker Compose: a request was accepted with HTTP 202, processed by the background worker, persisted successfully, and retrieved through the status endpoint with HTTP 200.

Environment: Python 3.13.2, Docker Desktop with WSL2, Redis 7 Alpine, SQLite, and Gemini semantic evaluation.

Large-scale throughput, P50/P95/P99 latency, precision, recall, F1 score, and burst-load benchmarks have not yet been experimentally established. No unmeasured performance figures are claimed.

## 7. Trade-Off Analysis & Scalability Limits

SQLite provides simple persistent storage and is suitable for the current prototype, but concurrent writes may become a bottleneck at higher throughput. Gemini semantic evaluation introduces external API latency and rate-limit dependencies. Redis Streams provides asynchronous decoupling but requires monitoring of pending jobs and queue backlog.

At 10× the target workload, likely bottlenecks include LLM API throughput, worker concurrency, Redis backlog, and SQLite write contention. Proposed improvements include horizontally scaling workers, introducing PostgreSQL for concurrent persistence, batching where appropriate, and adding distributed monitoring and rate-limit controls.

## 8. AI Assistance Audit Log

AI development assistance, including ChatGPT, was used for architecture refinement, implementation guidance, debugging, and documentation. Google Gemini was used as the semantic evaluation engine.

One implementation issue involved separate SQLite filesystems in the API and worker containers. The worker could not access the API's reservation records, causing audit persistence failures. This was diagnosed through Docker worker logs and corrected by mounting a shared named Docker volume at `/app/data` in both containers. The end-to-end asynchronous audit flow subsequently completed successfully. 

AI-generated suggestions were reviewed against actual execution results and automated tests rather than accepted without verification.
