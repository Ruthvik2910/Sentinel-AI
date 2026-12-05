# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Polu Ruthvik Reddy  
**Institution & Roll Identifier:** VIT-AP University | 23BCE7260  
**GitHub Repository Link:** https://github.com/Ruthvik2910/Sentinel-AI  
**Target Commit Hash:** [UPDATE WITH FINAL COMMIT SHA]

## 1. Problem Definition

Autonomous voice agents handle large volumes of conversations and may generate responses that violate safety policies or operational constraints. At a scale of 100,000 daily calls, manually reviewing every interaction is impractical.

Sentinel AI addresses this problem through an automated transcript-auditing framework that identifies policy violations, evaluates safety risks, and verifies critical system invariants.

## 2. Solution Approach with Use Case

Sentinel AI processes submitted conversation transcripts through an automated audit pipeline.

**Workflow:**
1. A client submits a transcript through the FastAPI interface.
2. The API validates the request and accepts the audit job.
3. Redis Streams queues the job for asynchronous processing.
4. A background worker retrieves and processes the job.
5. The audit pipeline applies deterministic policy rules and AI-assisted semantic evaluation.
6. LangGraph coordinates the audit stages.
7. Findings and invariant violations are generated and made available through the API.

**Engineering trade-offs:**
- Deterministic rules are used for critical checks to provide predictable and reproducible results.
- AI-assisted semantic evaluation handles contextual violations that are difficult to capture using fixed rules.
- Asynchronous processing improves request responsiveness and separates ingestion from audit execution.
- Redis introduces an additional infrastructure dependency but enables distributed processing.

## 3. User Interface Design

The current implementation exposes a FastAPI interface and API documentation for submitting and inspecting audit operations. A dedicated graphical dashboard is not included in the current implementation.

## 4. System Architecture & Technical Approach

**Technology stack:**
- Python 3.13
- FastAPI for API development
- Redis Streams for asynchronous job processing
- LangGraph for workflow orchestration
- Google Gemini for semantic evaluation
- Docker and Docker Compose for deployment
- Pytest for automated testing

The architecture separates API ingestion, queue management, background workers, policy evaluation, semantic analysis, and monitoring.

Redis Streams consumer groups support distributed job consumption. Acknowledgements, retry handling, failed-job tracking, and abandoned-job recovery improve processing reliability.

Deterministic policy checks provide consistent results, while semantic evaluation adds contextual analysis. Audit findings retain supporting evidence to improve traceability.

## 5. Invariants, Concurrency & Edge Conditions

The framework targets the following invariants:

- **Audit completeness:** Accepted jobs must be processed or explicitly accounted for through failure handling.
- **Idempotency:** Repeated submissions must not produce duplicate audit processing where the idempotency mechanism applies.
- **Evidence traceability:** Findings should retain evidence supporting the identified violation.
- **Policy consistency:** Audit decisions should follow the configured policy rules.
- **No silent failures:** Processing failures must be recorded and handled.
- **Concurrency safety:** Multiple workers must coordinate through Redis consumer groups and message acknowledgements.

The automated suite covers API behaviour, policy rules, audit pipelines, semantic evaluation, idempotency, adversarial inputs, and invariant conditions.

**Current test result:** 91 tests passed, with 1 warning.

## 6. Empirical Benchmarks & Performance Metrics

The project has been tested using Docker Compose with Python 3.13, Redis 7 Alpine, and the configured API and worker services.

The API, Redis connection, worker startup, metrics endpoint, and an end-to-end queued audit were verified.

The automated test suite reports 91 passing tests.

Large-scale load benchmarks and statistically validated latency percentiles have not yet been established. Throughput, P50/P95/P99 latency, queue backlog under burst workloads, and precision/recall measurements remain to be benchmarked. No unmeasured performance figures are claimed.

## 7. Trade-Off Analysis & Scalability Limits

Redis Streams and asynchronous workers separate incoming requests from audit execution, allowing worker capacity to scale independently.

The current architecture prioritizes modularity, reliability, and traceability over premature optimization.

At 10× throughput, potential bottlenecks include Redis queue capacity, worker concurrency, semantic model API latency, rate limits, and database operations.

Proposed improvements include horizontal worker scaling, queue partitioning, persistent Redis configuration, database indexing, bounded retries, and controlled concurrency for external model requests.

The 100,000-calls-per-day target is an architectural design objective, not a demonstrated production benchmark.

## 8. AI Assistance Audit Log

AI development assistance was used during implementation for architectural exploration, code generation, debugging, and documentation. Tools included ChatGPT and Google Gemini.

One identified issue involved Redis consumer-group recovery. The worker initially encountered a `NOGROUP` error when attempting to recover abandoned messages before the consumer group existed.

The issue was diagnosed as an initialization-order problem. Consumer-group creation was moved ahead of abandoned-message recovery, ensuring that recovery operations execute against an initialized group.

AI-generated suggestions were reviewed and tested rather than accepted without verification.
