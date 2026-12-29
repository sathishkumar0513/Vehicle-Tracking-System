# SAJO VTS — Vehicle & Bus Tracking Management System

Commercial multi-tenant SaaS platform for GPS fleet tracking, built for the Indian market.
Each company gets its own users, vehicles, GPS devices, drivers, trips, alerts, geofences,
reports and settings. No company can see another company's data.

| Item | Value |
|---|---|
| Product | SAJO VTS |
| Status | **Phase 1 — Authentication, tenancy, roles and RLS in progress** |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 18, Argon2id + JWT |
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
# 1. Create roles, sajo_vts_db, sajo_vts_test and local .env (reads admin password from env)
POSTGRES_ADMIN_PASSWORD='<postgres password>' python deployment/scripts/setup_local_db.py

# 2. Backend
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m alembic upgrade head       # apply migrations (owner role)
.venv/Scripts/python -m pytest                     # uses sajo_vts_test
.venv/Scripts/python scripts/create_super_admin.py --email admin@sajo.in --full-name "SAJO Admin"
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (new terminal)
cd frontend
pnpm install
pnpm dev
```

Phase 1 backend endpoints: `/api/v1/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/me`,
`/companies`, `/companies/{id}`, `/companies/{id}/activate|deactivate`, `/company/settings`,
`/users`, `/users/invite`, `/users/{id}`, `/roles`, `/vehicle-categories`, `/vehicles`
(list, create, get, patch, archive), `/devices` (list, register, get, patch),
`/devices/{id}/assign`, `/devices/{id}/unassign`, `/devices/{id}/assignments`,
`/devices/{id}/health`, `/devices/{id}/sync`, `/tracking/current`, `/tracking/positions`,
`/tracking/route`, `/tracking/trips`, `/trips`, `/trips/{id}`,
`/alerts`, `/alerts/{id}`, `/alerts/{id}/acknowledge`, `/alerts/{id}/resolve`,
`/alerts/{id}/notifications`, `/alerts/rules` (list, create, get, patch, delete), and WebSocket `/ws/tracking`
for live position updates.

Traccar integration (Phase 1, mock-tested; no live Traccar server locally):
- Device registration creates or links the Traccar device by IMEI when `TRACCAR_ENABLED=true`.
  `POST /api/v1/devices/{id}/sync` links older local devices.
- Live positions: `.venv/Scripts/python -m app.workers.traccar_consumer` runs the server-side
  WebSocket consumer and stores positions and current positions. The browser WebSocket
  `/ws/tracking` sends current positions and new alerts for subscribed tenant vehicles.
  The frontend live map UI (`frontend/src/features/tracking`) logs in with `/auth/login`,
  loads active vehicles, current positions and recent alerts through the existing APIs,
  subscribes to `/ws/tracking`, and shows live positions and alerts.
- The frontend alerts module (`frontend/src/features/alerts`, route `/alerts`) lists alerts
  with status and type filters and pagination, shows alert details and notification records
  with delivery logs, and lets users with `alerts.manage` acknowledge or resolve alerts.
  Users without `alerts.manage` can view alerts only.
- The frontend alert rules module (`frontend/src/features/alerts`, route `/alerts/rules`)
  lists alert rules and lets users with `alerts.manage` create, edit and delete them through
  the existing `/alerts/rules` APIs. Users without `alerts.manage` can view rules only.
- The frontend trips module (`frontend/src/features/trips`, route `/trips`) lists trips with
  vehicle, status and time filters and pagination, and shows trip details with summary
  values, the route on a Leaflet map and recorded trip events. It uses the existing
  `/trips` APIs and the `trips.read` permission.
- The frontend vehicles module (`frontend/src/features/vehicles`, route `/vehicles`) lists
  vehicles with search, category and status filters and pagination, and lets users with
  `vehicles.manage` create, edit and archive vehicles through the existing `/vehicles` and
  `/vehicle-categories` APIs. Users without `vehicles.manage` can view vehicles only.
- The frontend devices module (`frontend/src/features/devices`, route `/devices`) lists GPS
  devices with search, status filter and pagination, and shows device details, assignment
  history and device health. Users with `devices.manage` can register and edit devices;
  users with `devices.assign` can assign and unassign vehicles; users without those
  permissions can view devices only. `POST /devices/{id}/sync` is not shown in the UI while
  Traccar is disabled locally.
- The frontend users module (`frontend/src/features/users`, route `/users`) lists company
  users with search and shows user details. Users with `users.invite` can invite a user with
  a role (new users need a full name and password of at least 10 characters); users with
  `users.update` can edit name, phone, role and status; users with `users.remove` can remove
  a user. Role names come from `/roles` when the role has `roles.read`.
- The frontend company settings module (`frontend/src/features/settings`, route `/settings`)
  shows and edits the company profile through `/companies/{id}` and the company settings
  through `/company/settings`. Users with `company.read` can view them; users with
  `company.manage` can edit the profile (name, email, phone, address, timezone) and the
  settings (timezone, distance and speed units, currency, offline, overspeed and stoppage
  thresholds).
- Trip detection runs inside position ingestion. It creates `trips`, `trip_points` and
  `trip_events` rows and is read through `GET /api/v1/trips`, `GET /api/v1/trips/{id}` and
  `GET /api/v1/tracking/trips`. Thresholds are fixed in code for Phase 1.
- Alert rules and alerts are stored and served at `/api/v1/alerts` and
  `/api/v1/alerts/rules`. Overspeed, ignition, power-disconnect and geofence
  entry/exit rules are evaluated on position ingestion, inside the ingestion
  transaction. Offline and unusual-stoppage rules are evaluated by a periodic worker:
  `.venv/Scripts/python -m app.workers.alert_worker` (every
  `ALERT_OFFLINE_SCAN_SECONDS`, default 60 s). Cooldown is per rule and vehicle. The
  offline worker marks `current_positions.status` as `offline` when a rule threshold is
  reached, and a new fix clears it. Every new alert creates notification records; the
  notification worker `.venv/Scripts/python -m app.workers.notification_worker` writes
  delivery logs (`in_app` is delivered; email, SMS and WhatsApp fail until a provider is
  configured). Geofences support circle and polygon shapes at `/api/v1/geofences`, with
  entry/exit events at `GET /api/v1/geofences/events`. Entry/exit alerts are stored as
  normal `alerts` rows. Real notification providers are still pending.

Open `http://127.0.0.1:5173` for the web app and `http://127.0.0.1:8000/docs` for API docs.

## Current environment notes

- PostgreSQL 18.6 is installed and running on port 5432. Databases `sajo_vts_db` (dev) and
  `sajo_vts_test` (tests) exist, with roles `sajo_vts_owner` and `sajo_vts_app`.
- PostGIS is installed in the local PostgreSQL 18, but the geofence module does not use
  it. Circle and polygon shapes are stored in plain columns and JSONB, and inside checks
  run in Python. Entry and exit alerts are stored as `alerts` rows (`geofence_entry`,
  `geofence_exit`), with state in `geofence_states`.
- Docker, Redis, Nginx and Traccar are not installed yet. Docker-based compose files are
  prepared in `deployment/docker/` but have not been run. Login rate limiting is currently
  in-process; move it to Redis when Redis is available.
- `TRACCAR_ENABLED=false` in the local `.env` so device registration stays local. Set it to
  `true` (and set real Traccar credentials) only when a Traccar server is reachable. The
  Traccar client, device sync, IMEI mapping and position ingestion are covered by mocked
  tests only; they have not been run against a real Traccar server.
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
| 0 | Discovery, architecture, foundation | Complete |
| 1 | Auth, companies, memberships, roles, RLS / vehicles, GPS devices / Traccar, live map, trips, alerts | In progress — auth, tenancy, vehicles, GPS devices, Traccar device sync, position ingestion, tracking read APIs, live tracking WebSocket, trip detection, trip read APIs, alert rules, alert lifecycle APIs, overspeed/offline/stoppage/ignition/power alert evaluation, notification records and delivery logs, frontend live map UI with live positions and alerts, frontend alerts module (filters, details, notification records, acknowledge/resolve), frontend alert rules module (list, create, edit, delete), frontend trips module (filters, details, route map, events), frontend vehicles module (search, filters, create, edit, archive), frontend devices module (search, status filter, register, edit, assign/unassign, assignment history, health), frontend users module (search, invite, edit, remove), frontend company settings module (profile and settings view/edit) done; emergency and device-online alert types evaluated on position ingestion; backend and frontend drivers module (list, create, edit, archive) added; backend and frontend reports module (daily, trips, distance, idle, overspeed, offline vehicles, device health, fleet utilization) added; geofence module (circle and polygon CRUD, Python inside checks, `geofence_states` state tracking, entry/exit alerts as alerts rows, `/geofences/events` endpoint, frontend geofences page with events list) added; device-online alert type added; notification providers pending |
| 2 | Full fleet features, trips, geofences, alerts, reports | Not started |
| 3 | SaaS admin, plans, billing | Not started |
| 4 | Pilot with 3–5 physical devices, security audit, AWS | Not started |
| 5 | Mobile apps and advanced analytics | Not started |
