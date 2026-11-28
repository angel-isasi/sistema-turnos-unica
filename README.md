# Sistema de Turnos UNICA

[![CI](https://github.com/angel-isasi/sistema-turnos-unica/actions/workflows/ci.yml/badge.svg)](https://github.com/angel-isasi/sistema-turnos-unica/actions/workflows/ci.yml)

A queue management system for the administrative offices of Universidad Nacional San Luis Gonzaga (UNICA, Peru). Students take a ticket from their phone and follow their place in line. Staff call and serve tickets from their window, and managers get reports and a full audit trail.

I designed and built the whole system: frontend, backend, data model and cloud infrastructure.

![Student ticket screen](docs/screenshots/student-ticket.jpg)

## Live demo

**https://sistema-turnos-unica.vercel.app**

Use the one-click buttons on the login screen, or sign in manually:

| Role | Email | Password | What you can do |
|---|---|---|---|
| Student | `alumno@demo.test` | `DemoAlumno2026` | Take a ticket and watch your position in the queue |
| Staff | `admin@demo.test` | `DemoAdmin2026` | Call and serve tickets, view reports, audit log and users |

The demo is safe to explore. All people and data are fictional, creating users and services is disabled, and the database resets every day with two weeks of realistic history. If the API has been idle, the first request takes a few seconds while AWS Lambda starts. The UI shows a "waking up the server" notice while it waits.

**Suggested tour:** sign in as **Student** and take a ticket → sign out, sign in as **Staff** → *Atención* → call next / mark as served → *Reportes* → *Auditoría* (every action you just took is there).

## Features

- **Self-service tickets:** per-service daily numbering (`C-001`, `M-014`…), live queue, position and estimated wait based on real service times.
- **Service window:** call the next ticket, mark it as served or as a no-show, live timer and today's history.
- **Reports:** issued, served and cancelled tickets, average wait and service time, daily chart and per-service breakdown (today / week / month, Peru time zone).
- **Audit log:** a single middleware records every relevant action, including failed logins and rate-limited requests, with user, IP and result. Can be exported to CSV.
- **Security:** JWT auth, bcrypt password hashes, role checks enforced in the API (not only hidden in the UI), restricted CORS, and per-IP rate limiting on login and ticket creation.
- **Correct under concurrency:** one active ticket per student, one open service per operator, and two operators can never call the same ticket. All three rules are enforced with DynamoDB transactions and conditional writes, not read-then-write checks.

## Screenshots

| Login with demo accounts | Service window |
|---|---|
| ![Login](docs/screenshots/login.jpg) | ![Service window](docs/screenshots/service-window.jpg) |
| **Reports** | **Audit log** |
| ![Reports](docs/screenshots/reports.jpg) | ![Audit log](docs/screenshots/audit-log.jpg) |

## Tech stack

- **Frontend:** React 19, Vite, React Router, Tailwind CSS v4, shadcn/ui, deployed on Vercel.
- **Backend:** Python 3.13, FastAPI, Pydantic, PyJWT, bcrypt, running on AWS Lambda through Mangum.
- **Database:** Amazon DynamoDB (single-table design with a sparse index for the live queue).
- **Infrastructure:** AWS CloudFormation, Lambda Function URL, EventBridge (daily demo reset), CloudWatch alarms.
- **Quality:** pytest with moto (in-memory DynamoDB), GitHub Actions on every push.

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| V[Vercel<br/>React SPA]
    U -->|REST + JWT| L[AWS Lambda<br/>FastAPI via Function URL]
    L --> D[(DynamoDB<br/>single table)]
    E[EventBridge<br/>daily 4 am] -->|reset demo| L
    A[CloudWatch alarms] -->|too many calls| B[Brake Lambda<br/>concurrency = 0]
```

- **Single-table design.** Users, services, tickets, locks, counters, audit entries and rate-limit windows share one table, partitioned by type. Ticket keys start with an ISO timestamp, so date-range reports are a single ordered query. A sparse global index holds only waiting and called tickets, so the live queue never scans history.
- **Zero cost by design.** Everything runs inside the AWS *always-free* tier. DynamoDB uses fixed provisioned capacity, so it throttles instead of billing. Logs expire after 7 days, and TTL deletes old audit entries and counters. CloudWatch alarms trigger an emergency brake if call volume ever approaches the free Lambda quota. The brake is released automatically every day.
- **Stateless API.** No in-memory state: rate limits and locks live in DynamoDB, so any Lambda instance can serve any request.

## Run locally

No AWS account needed: `dev_local.py` simulates DynamoDB in memory with moto and loads the full demo data.

**Backend** (Python 3.12+)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python dev_local.py                # http://localhost:8000 (API docs at /docs)
```

**Frontend** (Node.js 20+)

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

The frontend calls `http://localhost:8000` by default (see `frontend/.env.example`). Sign in with the demo accounts above.

## Tests

```bash
cd backend
pytest -v
```

56 tests run against an in-memory DynamoDB and cover:

- **Auth:** login, generic error messages, tampered and expired tokens.
- **Roles:** every back-office endpoint rejects students and anonymous users.
- **Ticket lifecycle:** numbering, queue order, served/no-show, one active ticket per student, operators competing for the same ticket.
- **Reports and audit log.**
- **Rate limiting:** login and ticket creation.
- **Demo:** guards, daily reset and the Lambda entrypoint.

GitHub Actions runs them, plus the frontend lint and build, on every push.

## Deploy your own

With the AWS CLI configured:

```bash
cd backend
python ../infra/desplegar.py crear     # stack + code + demo data; prints the API URL
python ../infra/desplegar.py estado    # health check and brake status
```

Then set `VITE_API_URL` to that URL in your Vercel project (root directory `frontend`). See `infra/plantilla.yaml` for every resource and its free-tier limits.

## Project structure

```
backend/     FastAPI app, DynamoDB repository, demo data, tests
frontend/    React SPA
infra/       CloudFormation template and deploy script
```
