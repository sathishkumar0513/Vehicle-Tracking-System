# SAJO VTS — Vehicle & Bus Tracking Management System

Commercial multi-tenant SaaS platform for GPS fleet tracking, built for the Indian market.
Each company gets its own users, vehicles, GPS devices, drivers, trips, alerts, geofences,
reports and settings. No company can see another company's data.

| Item | Value |
|---|---|
| Product | SAJO VTS |
| Status | **Phase 0 — Foundation and architecture** |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 18 |
| Frontend | React, Vite, TypeScript, Tailwind CSS, Leaflet (Phase 1) |
| GPS layer | Traccar 6.x (server-side integration only) |
| Local dev | Windows + Git Bash, PostgreSQL 18.6 (installed) |
| Production target | AWS EC2 + Docker Compose + Nginx + RDS PostgreSQL |

## Repository layout

```
backend/       FastAPI application, models, schemas, services, Traccar integration, tests
frontend/      React + Vite + TypeScript application skeleton
deployment/    Docker Compose, Dockerfiles, Nginx config, setup and backup scripts
docs/          Architecture, database, API, GPS, security, deployment and pilot docs
.env.example   Environment template (copy to .env; never commit .env)
```

## Quick start (local)

Prerequisites: Python 3.12, Node.js 22+, PostgreSQL 18.

```bash
# 1. Create the database, roles and local .env (asks nothing; reads admin password from env)
POSTGRES_ADMIN_PASSWORD='<postgres password>' python deployment/scripts/setup_local_db.py

# 2. Backend
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (new terminal)
cd frontend
pnpm install
pnpm dev
```

Open `http://127.0.0.1:5173` for the web app and `http://127.0.0.1:8000/docs` for API docs.

## Current environment notes

- PostgreSQL 18.6 is installed and running on port 5432.
- **PostGIS is not installed** in the local PostgreSQL 18. Geofence spatial work needs it
  before Phase 1 geofence tasks.
- Docker, Redis, Nginx and Traccar are not installed yet. Docker-based compose files are
  prepared in `deployment/docker/` but have not been run.
- `deployment/docker/docker-compose.yml` defines PostGIS, Redis and Traccar for local use
  once Docker Desktop is installed.

## Security rules (non-negotiable)

1. Never commit `.env` or real credentials. Use `.env.example` as the template.
2. Traccar credentials stay on the server. Browsers only talk to FastAPI.
3. Every tenant-owned table has `tenant_id` and PostgreSQL Row-Level Security.
4. Never derive the active tenant from a frontend-supplied ID. Use the user's membership.
5. Never modify Traccar's database tables. Use its REST API and WebSocket.
6. Never invent GPS data. Store missing values as `NULL` and keep the source timestamp.
7. Never report simulated GPS tests as physical hardware tests.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database design](docs/DATABASE.md)
- [API contract](docs/API.md)
- [GPS integration](docs/GPS-INTEGRATION.md)
- [Security](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Pilot testing](docs/PILOT-TESTING.md)
- [Hardware questionnaire](docs/HARDWARE-QUESTIONNAIRE.md)

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 0 | Discovery, architecture, foundation | In progress |
| 1 | Auth, tenants, Traccar, live map, trips, alerts | Not started |
| 2 | Full fleet features, trips, geofences, alerts, reports | Not started |
| 3 | SaaS admin, plans, billing | Not started |
| 4 | Pilot with 3–5 physical devices, security audit, AWS | Not started |
| 5 | Mobile apps and advanced analytics | Not started |
