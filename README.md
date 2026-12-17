## Overview

A deterministic HTTP tool layer built for Alcovia's AI assistant using Python, FastAPI and Pydantic. The implementation focuses on data accuracy, privacy, input validation and safe state management. It normalizes inconsistent datasets, enforces role-based authorization and applies business rules without relying on an external LLM or database.
## Quickstart (Local Setup)

**Prerequisite:** Python 3.12 or later.

### 1. Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 3. Start the server

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. Access the API

- Swagger UI: http://127.0.0.1:8000/docs
- Tool catalog: http://127.0.0.1:8000/tools

## System Architecture

```mermaid
flowchart TD
    A[Client / AI Assistant] --> B[FastAPI]
    B --> C[Tool Registry and Dispatcher]
    C --> D[Authorization and Argument Validation]
    D --> E[Tool Handlers]
    E --> F[Response Formatting]
    E --> G[Scheduling Policies]
    E --> H[In-Memory Store]
    G --> H
    I[Original JSON Data] --> J[Data Normalization]
    J --> H
    H --> K[Action Log JSONL]
    B -->|POST /reset| H
    F --> A
```
## Data Cleaning and Decisions
- **Duplicate records:** Session `S057` appears twice. Identical duplicates are removed, while conflicting duplicates are rejected.
- **Inconsistent date formats:** Progress logs contain both `DD/MM/YYYY` and `YYYY-MM-DD` formats. All dates are normalized to `YYYY-MM-DD`.
- **Inconsistent student references:** Progress log `L010` references `st003` instead of `ST003`. Stored references are resolved to canonical IDs.
- **Mixed timezones:** Sessions contain both UTC and IST timestamps. All timestamps are converted to timezone-aware IST.
- **Fixed application clock:** All time-dependent operations use `meta.json` rather than the system clock to ensure reproducible results.
- **Inconsistent names:** Leading whitespace, capitalization and partial name searches are handled through normalization without changing the original identity.
- **Missing records:** Student `ST015` has no roadmap or progress entries. The API returns `not_found` for the missing roadmap and an empty list for progress.
- **Contradictory information:** Student `ST002` has a completed milestone contradicted by a newer progress log (`L057`). The API returns `needs_clarification` instead of guessing its status.
- **Outdated session status:** Session `S006` is marked scheduled despite being in the past. Past and upcoming sessions are classified using their timestamps without altering the stored status.
- **Missing summaries:** Null, empty and whitespace-only session summaries are consistently returned as `null`.
- **Outdated FAQ policies:** Conflicting rescheduling and refund policies are resolved using their latest update dates (`F017` and `F018`).
- **Restricted information:** Internal session notes, contact details and unauthorized FAQs are excluded using role-based authorization and explicit response-field allowlists.
- **Prompt injection:** Instruction-like content within session notes is treated as untrusted data and excluded from tool responses.
- **Winter-break inconsistency:** The existing booking `S068` is preserved, but rescheduling into the winter-break period is prohibited.
- **Ambiguous FAQ queries:** Deterministic lexical matching is used to retrieve relevant current policies. Unsupported or insufficiently matched queries return empty results rather than generated answers.

## Engineering Decisions and Assumptions

- **In-memory storage:** The dataset is small, so an in-memory store is used instead of introducing a database or additional infrastructure.
- **Centralized authorization:** Access permissions are checked before tool execution. Caller identity is assumed to be authenticated by the upstream application.
- **Response allowlisting:** Only explicitly permitted fields are returned to prevent accidental exposure of private information.
- **Concurrency:** A single lock synchronizes operations to prevent conflicting updates and rescheduling quota violations.
- **Action logging:** Successful actions are recorded in JSONL. Rejected actions do not modify state or create audit records.
- **Rescheduling notice:** The 12-hour notice requirement applies to the original scheduled session.
- **Monthly quota:** The maximum of three successful reschedules is calculated per student per IST action calendar month.
- **Scheduling conflicts:** Overlapping student or mentor bookings are prohibited, while adjacent sessions are allowed.
- **FAQ retrieval:** Deterministic keyword and synonym matching is used instead of external AI services.
- **Contradictory data:** Explicit conflicts between newer progress logs and completed milestones require clarification rather than automatic correction.

## Known Limitations

- FAQ search may miss unfamiliar paraphrases or return related entries that do not fully answer a query.
- Roadmap contradiction detection recognizes explicit incomplete-status statements but cannot interpret arbitrary natural-language contradictions.
- In-memory state is not retained across server restarts.
- The application is designed for single-process execution. multiple server workers would require shared state and synchronization.
- Scheduling checks use the available session records and cannot verify external mentor availability.
- Authentication is assumed to be handled upstream, so the service should not be exposed publicly without additional authentication.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python | Application logic and data processing |
| FastAPI | REST API framework |
| Pydantic | Request validation and JSON schema generation |
| JSON | Source datasets |
| JSONL | Action logging |
| Pytest | Automated testing |
| Ruff | Code linting |
| Swagger / OpenAPI | Interactive API documentation |

## API Endpoints

| Method | Endpoint | Access Control | Purpose |
|---|---|---|---|
| GET | `/tools` | None | Return tool names, descriptions and argument schemas |
| POST | `/reset` | None | Restore original data and clear the action log |
| POST | `/tools/list_students` | Caller scope | List authorized students with optional name filtering |
| POST | `/tools/get_roadmap` | Student scope | Retrieve goals and milestones; flag conflicting information |
| POST | `/tools/list_sessions` | Student scope | Retrieve chronological past, upcoming or all sessions |
| POST | `/tools/get_progress` | Student scope | Retrieve progress entries within an inclusive date range |
| POST | `/tools/search_faqs` | Role scope | Retrieve relevant, current and authorized FAQs |
| POST | `/tools/reschedule_session` | Session scope | Reschedule sessions subject to notice, quota, blackout and conflict checks |
| POST | `/tools/escalate_to_coach` | Student scope | Record an escalation task for the assigned coach |
| POST | `/tools/log_feedback` | Student scope | Record feedback or complaints |

## Testing

Install development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Run the complete test suite:

```bash
python -m pytest -q
```

Output:

```text
215 passed in 1.01s
```

Run code linting:

```bash
python -m ruff check app tests
```

Output:

```text
All checks passed!
```

Test coverage includes authorization, data normalization, API contracts,
conflicting records, scheduling policies, concurrent requests, malformed
inputs, prompt injection, audit logging and state restoration.

## Repository Layout

```text
sde-intern-take-home/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI application and endpoints
│   ├── auth.py              # Caller authorization
│   ├── schemas.py           # Request and response schemas
│   ├── store.py             # In-memory state and action logging
│   ├── normalization.py     # Data cleaning and normalization
│   ├── policies.py          # Scheduling business rules
│   ├── registry.py          # Tool definitions and registration
│   ├── responses.py         # Response formatting
│   └── tools/
│       ├── __init__.py
│       ├── students.py
│       ├── roadmaps.py
│       ├── sessions.py
│       ├── progress.py
│       ├── faqs.py
│       └── actions.py
├── data/                    # Original JSON datasets
├── tests/                   # Automated tests and fixtures
├── requirements.txt         # Runtime dependencies
├── requirements-dev.txt     # Testing and linting dependencies
├── .gitignore
├── ASSIGNMENT.md
└── README.md
```
