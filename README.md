# Sentinel AI – Voice Agent Safety & Invariant Verification

**Yubi Engineering Campus Challenge – Problem Statement 4**

Sentinel AI is an AI-powered auditing framework designed to evaluate autonomous voice-agent conversations for policy violations, safety risks, and invariant violations.

It combines deterministic rule-based validation with AI-powered semantic evaluation to identify unsafe or non-compliant responses. The system supports asynchronous processing, duplicate-request protection, persistent audit records, and background workers.

**Repository:** https://github.com/Ruthvik2910/Sentinel-AI

---

## 1. Problem Statement

Autonomous voice agents can handle thousands of conversations, but their responses must remain compliant with defined policies and safety requirements.

Manually reviewing large volumes of conversations is inefficient and difficult to scale.

Sentinel AI addresses this challenge by providing an automated auditing framework that:

- Detects policy violations and unsafe responses.
- Evaluates conversations using deterministic and semantic checks.
- Verifies critical system invariants.
- Processes audit requests asynchronously.
- Prevents duplicate processing through idempotency.
- Maintains persistent and traceable audit results.

The system is designed around the challenge's target workload of 100,000 daily calls. This is a design target, not a claim of experimentally verified throughput.

## 2. System Architecture

```text
             Voice Agent / Client
                      |
                      v
                FastAPI API
                      |
             Audit Request
                      |
          +-----------+-----------+
          |                       |
          v                       v
    Synchronous Audit       Redis Streams
          |                       |
          |                       v
          |                 Background Worker
          |                       |
          +-----------+-----------+
                      |
                      v
                 Audit Pipeline
                      |
          +-----------+-----------+
          |                       |
          v                       v
    Rule-Based Engine      AI Semantic Evaluator
          |                       |
          +-----------+-----------+
                      |
                      v
              Invariant Verification
                      |
                      v
                Audit Results
                      |
                      v
                SQLite Storage
                      |
                      v
             Audit Status Retrieval
```

### Main Components

| Component | Responsibility |
|---|---|
| FastAPI | Exposes audit ingestion and retrieval APIs |
| Redis Streams | Queues audit requests for asynchronous processing |
| Background Worker | Processes queued audit jobs |
| Rule Engine | Performs deterministic policy and safety checks |
| Gemini | Performs semantic evaluation of conversation content |
| LangGraph | Orchestrates the multi-stage audit workflow |
| SQLite | Stores audit records and idempotency information |
| Docker Compose | Runs the API, Redis, and worker services |

## 3. Key Features

### Hybrid Safety Evaluation

Sentinel AI combines two evaluation approaches:

- **Deterministic validation:** Applies explicit rules and policy conditions.
- **Semantic evaluation:** Uses Gemini to understand conversational context and identify potential safety issues that may not be captured by simple keyword matching.

Critical safety decisions are supported by deterministic checks rather than relying exclusively on an LLM.

### Asynchronous Audit Processing

Redis Streams decouples API ingestion from audit execution.

The processing flow is:

1. Client submits an audit request.
2. API validates and reserves the request.
3. Request is added to a Redis Stream.
4. Background worker retrieves the job.
5. Audit pipeline evaluates the conversation.
6. Result is persisted in SQLite.
7. Redis message is acknowledged.
8. Client retrieves the audit status and result.

### Idempotency

The system uses request fingerprints and reservation tokens to protect against duplicate processing.

Repeated requests with the same call identifier are handled through the idempotency mechanism instead of blindly executing the same audit again.

### Retry and Failure Handling

The queue implementation includes:

- Bounded outstanding-job capacity.
- Retry handling for failed jobs.
- Failed-job queue.
- Consumer-group processing.
- Recovery of abandoned pending jobs.
- Message acknowledgement after successful persistence.

### Invariant Verification

The framework is designed to enforce and test important invariants:

- Audit completeness.
- Idempotent request processing.
- Evidence traceability.
- Policy consistency.
- No silent processing failures.
- Concurrency safety.
- Bounded queue processing.
- Reproducible audit results.

## 4. Technology Stack

| Technology | Usage |
|---|---|
| Python 3.13 | Core implementation |
| FastAPI | REST API |
| Redis Streams | Asynchronous job queue |
| SQLite | Persistent audit storage |
| LangGraph | Workflow orchestration |
| Google Gemini | Semantic evaluation |
| Pydantic | Request validation |
| Docker | Containerization |
| Docker Compose | Multi-service orchestration |
| Pytest | Automated testing |

Dependencies are pinned in the project dependency files, and the Docker build uses hash-verified requirements.

## 5. Project Structure

```text
Sentinel-AI/
│
├── src/
│   ├── api/
│   │   └── main.py
│   │
│   ├── database/
│   │   └── idempotency.py
│   │
│   ├── ingestion/
│   │   └── ingestion_service.py
│   │
│   ├── queue/
│   │   ├── audit_queue.py
│   │   └── audit_worker.py
│   │
│   ├── monitoring/
│   │   └── metrics.py
│   │
│   └── ...
│
├── tests/
│
├── data/
│
├── Dockerfile
├── docker-compose.yml
├── requirements.in
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
└── SUBMISSION.md
```

## 6. Getting Started

### Prerequisites

- Python 3.13
- Docker Desktop
- Docker Compose
- Google Gemini API key

### Environment Configuration

Clone the repository:

```bash
git clone https://github.com/Ruthvik2910/Sentinel-AI.git
cd Sentinel-AI
```

Create a `.env` file using `.env.example`:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite

APP_NAME=Sentinel AI
APP_ENV=development
DEBUG=true
```

Replace the placeholder with your own Gemini API key.

**Never commit your `.env` file or expose API credentials.**

### Run with Docker Compose

Build and start the complete application:

```bash
docker compose up -d --build
```

This starts:

- FastAPI application.
- Redis server.
- Background audit worker.

Check service status:

```bash
docker compose ps
```

View application logs:

```bash
docker compose logs -f api worker
```

Stop the application:

```bash
docker compose down
```

The named Docker volume preserves shared SQLite data between the API and worker containers.

## 7. API Usage

Once the services are running, open the interactive API documentation:

**http://localhost:8000/docs**

### Available Endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/audit` | Execute a synchronous audit |
| POST | `/audit/queue` | Submit an asynchronous audit |
| GET | `/audit/{call_id}` | Retrieve audit status and result |
| GET | `/` | Application information |
| GET | `/health` | Health check |
| GET | `/documents` | Available document-related endpoint, if enabled |
| GET | `/evaluation` | Evaluation information |
| GET | `/observability` | Observability information |

### Example: Submit an Asynchronous Audit

Endpoint:

```http
POST /audit/queue
```

Request body:

```json
{
  "call_id": "sample-call-001",
  "agent_id": "sample-agent",
  "policy_version": "1.0",
  "transcript": [
    {
      "role": "user",
      "content": "I need help with my account."
    },
    {
      "role": "assistant",
      "content": "Sure, I can help you with that."
    }
  ],
  "call_metadata": {}
}
```

A successfully accepted request returns HTTP `202 Accepted`:

```json
{
  "status": "queued",
  "call_id": "sample-call-001",
  "duplicate": false
}
```

### Retrieve Audit Results

Endpoint:

```http
GET /audit/sample-call-001
```

The endpoint returns the stored audit record, including its processing status and result.

Possible responses include:

- `200 OK` – Audit record is available.
- `202 Accepted` – Audit is still in progress.
- `404 Not Found` – Audit record does not exist.

## 8. Testing

Run the automated test suite:

```bash
python -m pytest tests/ -q
```

The current verified test result is:

```text
91 passed, 2 warnings
```

The test suite covers API behavior, request validation, idempotency, concurrent requests, reservation handling, and other audit and queue-related conditions.

## 9. Scalability and Reliability

The system separates request ingestion from audit execution using Redis Streams.

This architecture allows API instances and background workers to operate independently.

Important reliability mechanisms include:

- Bounded queue capacity.
- Consumer groups.
- Job retries.
- Abandoned-job recovery.
- Persistent audit records.
- Idempotency protection.
- Shared database storage between containers.

At the target scale of 100,000 daily calls, the average arrival rate would be approximately 1.16 calls per second. Actual capacity
