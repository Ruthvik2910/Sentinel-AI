# Sentinel AI – AI Voice Agent Safety & Invariant Verification

Sentinel AI is an AI-powered safety auditing framework designed to monitor autonomous voice-agent interactions, identify policy violations, and verify critical system invariants.

It provides an asynchronous auditing pipeline using FastAPI, Redis Streams, Python-based rule evaluation, semantic evaluation, and LangGraph orchestration.

## 1. Problem Statement

Autonomous voice agents can generate responses that violate business policies, disclose sensitive information, or provide unsafe guidance.

Sentinel AI addresses this challenge by auditing voice-agent transcripts and identifying potential safety violations while maintaining evidence traceability and reliable job processing.

## 2. Key Features

- **Automated Auditing:** Processes voice-agent transcripts through an audit pipeline.
- **Rule-Based Evaluation:** Uses deterministic rules to identify policy violations.
- **Semantic Evaluation:** Supports AI-based evaluation for contextual safety analysis.
- **Invariant Verification:** Checks critical conditions during the auditing process.
- **Adaptive Agent Orchestration:** Uses LangGraph for structured audit workflows.
- **Asynchronous Processing:** Uses Redis Streams to separate API ingestion from audit execution.
- **Backpressure:** Limits outstanding jobs to prevent uncontrolled queue growth.
- **Retry Handling:** Retries failed jobs and moves permanently failed jobs to a separate queue.
- **Idempotency Support:** Provides mechanisms to prevent duplicate audit processing.
- **Graceful Shutdown:** Allows workers to finish their current operation before stopping.
- **Abandoned Job Recovery:** Periodically checks for jobs abandoned by inactive workers.

## 3. System Architecture

```text
       Voice Agent / Client
                |
                v
          FastAPI Server
                |
                v
        Redis Stream Queue
                |
                v
          Audit Worker
                |
                v
       Audit Pipeline
                |
        +-------+-------+
        |               |
        v               v
   Rule Engine    Semantic Evaluator
        |               |
        +-------+-------+
                |
                v
      Invariant Verification
                |
                v
       Audit Results / Findings
```

### Technology Stack

| Component | Technology |
|---|---|
| Backend API | FastAPI |
| Programming Language | Python 3.13 |
| AI Evaluation | Google Gemini |
| Agent Orchestration | LangGraph |
| Queue Management | Redis Streams |
| Data Validation | Pydantic |
| Testing | Pytest |
| Containerization | Docker |
| Service Orchestration | Docker Compose |

## 4. Project Structure

```text
Sentinel-AI/
│
├── src/
│   ├── api/
│   │   ├── main.py
│   │   └── schemas.py
│   │
│   ├── agents/
│   │   └── audit_graph.py
│   │
│   ├── database/
│   │   └── idempotency.py
│   │
│   ├── evaluation/
│   │   ├── audit_pipeline.py
│   │   ├── invariant_checker.py
│   │   ├── rule_engine.py
│   │   └── semantic_evaluator.py
│   │
│   ├── ingestion/
│   │   └── ingestion_service.py
│   │
│   ├── monitoring/
│   │
│   ├── policies/
│   │   ├── policy_definitions.py
│   │   └── policy_validator.py
│   │
│   └── queue/
│       ├── redis_client.py
│       ├── audit_queue.py
│       └── audit_worker.py
│
├── tests/
├── dashboard/
├── data/
├── .env.example
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── README.md
└── SUBMISSION.md
```

## 5. Getting Started

### Prerequisites

- Python 3.13
- Docker Desktop
- Docker Compose
- Google Gemini API key (for semantic evaluation)

### Configuration

Clone the repository:

```bash
git clone https://github.com/YOUR_USERNAME/Sentinel-AI.git
cd Sentinel-AI
```

Create your environment file:

```bash
cp .env.example .env
```

Configure your `.env` file:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

APP_NAME=Sentinel AI
APP_ENV=development
DEBUG=true
```

Never commit your actual `.env` file or API keys.

### Run with Docker Compose

Start the complete application:

```bash
docker compose up --build -d
```

Check the running services:

```bash
docker compose ps
```

View API logs:

```bash
docker compose logs -f api
```

View worker logs:

```bash
docker compose logs -f worker
```

Stop the application:

```bash
docker compose down
```

### Run Locally

Create and activate a virtual environment.

Windows:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Start Redis separately, configure `REDIS_HOST` if necessary, and start the API:

```bash
uvicorn src.api.main:app --reload
```

In another terminal, start the worker:

```bash
python -m src.queue.audit_worker
```

## 6. API Documentation

Once the API is running, access the interactive Swagger documentation:

**http://localhost:8000/docs**

Root endpoint:

```http
GET /
```

Health response:

```json
{
  "message": "Welcome to Sentinel AI",
  "status": "running"
}
```

Additional API endpoints are documented through Swagger.

## 7. Testing

Run the complete test suite:

```bash
python -m pytest tests/ -q
```

The current development test run completed with:

- 91 tests passed.
- 1 deprecation warning from an installed dependency.

These results represent the current local test run, not a performance or production-scale benchmark.

## 8. Reliability and Safety Considerations

Sentinel AI incorporates several reliability principles:

- **Audit Completeness:** Jobs are tracked through queue processing and acknowledgement.
- **Idempotency:** Duplicate processing is addressed through dedicated idempotency mechanisms.
- **Evidence Traceability:** Audit findings should be linked to their supporting evidence.
- **Backpressure:** Outstanding jobs are limited to protect processing capacity.
- **Retry Management:** Failed jobs are retried and eventually moved to a failed-job queue.
- **Recovery:** Abandoned Redis Stream jobs can be reclaimed by active workers.
- **Graceful Shutdown:** Workers handle shutdown signals and attempt to finish current processing.
- **Deterministic Safety Checks:** Critical policy checks remain grounded in explicit rules rather than relying entirely on AI-generated decisions.

## 9. Limitations and Future Improvements

Current development focuses on transcript-based auditing and asynchronous processing.

Future improvements include:

- Real-time audio transcription integration.
- Comprehensive monitoring and operational dashboards.
- Large-scale load and stress testing.
- Improved audit persistence and reporting.
- Expanded adversarial evaluation datasets.
- Production-grade authentication and access control.
- Persistent Redis storage and operational recovery testing.

## 10. Project Goal

Sentinel AI aims to make autonomous voice-agent systems more reliable, accountable, and safer through continuous auditing, policy verification, and invariant-based validation.
