# SAJO VTS — Architecture

## 1. Purpose

SAJO VTS is a multi-tenant SaaS platform. Multiple companies use one deployment, and each
company's data is isolated at the application layer and at the database layer.

## 2. System context

```
GPS trackers (AIS-140 / GT06 / Traccar-supported)
        |  TCP/UDP GPS protocols on restricted ports
        v
Traccar GPS server  (own database, own schema; never modified directly)
        |  REST API + persistent server-side WebSocket
        v
SAJO FastAPI backend  /api/v1  +  /ws/tracking
        |-------------------------------|
        v                               v
PostgreSQL + PostGIS (sajo_vts_db)     Redis
  - RLS, tenant_id on every row          - cache, rate limits, pub/sub hub
  - time-partitioned positions           - Celery broker
                                         v
                                  Celery workers
                                  - Traccar WebSocket consumer
                                  - trips, alerts, geofences
                                  - notifications, reports, retention
        |
        v
React frontend (Vite + TypeScript + Leaflet) -> SAJO VTS dashboard
```

## 3. Component responsibilities

| Component | Owns | Must not do |
|---|---|---|
| Traccar | Device protocols, IMEI identity, raw positions, Traccar events | Hold SAJO business data; be reachable from browsers |
| FastAPI | Auth, tenancy, RBAC, fleet data, trips, alerts, geofences, reports, WebSocket fan-out | Decode GPS protocols; store Traccar admin credentials in frontend code |
| PostgreSQL | Business data, RLS policies, spatial data, audit | Be publicly reachable |
| Redis | Cache, rate limits, job queue, cross-process fan-out | Be publicly reachable |
| Workers | Traccar WS ingestion, alert evaluation, notifications, report exports, retention | Bypass tenant context |
| Frontend | UI, map, forms, live updates through FastAPI WebSocket | Call Traccar directly; trust client-supplied tenant IDs |

## 4. Architecture rules

1. Traccar handles GPS device communication and protocol decoding.
2. FastAPI handles all SAJO business logic.
3. Traccar keeps its own database (for example `traccar_db`). SAJO uses `sajo_vts_db`.
   SAJO never reads or writes Traccar tables directly.
4. Integration uses only the Traccar REST API and WebSocket, server-side.
5. One persistent server-side WebSocket connection to Traccar. Reconnects with exponential
   backoff. Events and positions are mapped to SAJO tenants by device IMEI / Traccar device ID.
6. Live positions go to clients through `/ws/tracking`, after JWT authentication and
   tenant + vehicle authorization. Clients subscribe only to vehicles they may view.
7. Traccar admin credentials live only in backend environment variables. Never in React.
8. GPS protocol listener ports are open only to the trackers. Traccar's web/API port is
   private (Docker network / localhost).
9. Secrets come from environment variables locally and AWS Secrets Manager in production.
10. No microservices beyond the agreed components.

## 5. Multi-tenancy model

- `companies` is the tenant root. Every tenant-owned row has `tenant_id uuid NOT NULL`.
- `users` are global identities. `memberships` links a user to a company with a role.
- A user can belong to more than one company. The active company is selected from the
  user's memberships. A company ID sent by a browser is a *request*, never proof.
- Every request:
  1. Validates the JWT access token.
  2. Loads the membership for the requested/active company.
  3. Rejects the request if no active membership exists.
  4. Checks granular permission (resource + action) in `role_permissions`.
  5. Checks vehicle-level access in `user_vehicle_permissions` when restricted.
  6. Opens a database transaction and sets tenant context with
     `SELECT set_config('app.tenant_id', :tenant_id, true);`
  7. Runs the handler; RLS filters every query.
- Platform (SAJO Super Admin) operations use separate, explicitly authorized service
  functions. They are audit-logged. There is no normal "bypass RLS" path for app traffic.

### Roles

| Role | Scope |
|---|---|
| SAJO Super Admin | Platform admin: companies, plans, platform health. No silent access to tenant data. |
| Company Admin | Full control inside one company: profile, users, vehicles, devices, drivers, rules, reports. |
| Fleet Manager | Manage assigned vehicles, drivers, trips, operational alerts, reports. |
| Dispatcher | View live vehicles, monitor activity, view/manage permitted trips. |
| Viewer | Read-only access to assigned vehicles and reports. |

Permissions are stored as rows (`permissions`, `role_permissions`), for example
`vehicles.read`, `vehicles.write`, `devices.assign`, `trips.read`, `reports.export`.
Role names alone never grant access.

## 6. GPS position pipeline

```
Device -> Traccar -> (REST/WS) -> Traccar consumer (backend/app/integrations/traccar)
       -> TraccarPositionMapper -> validation -> tenant device lookup by IMEI
       -> positions (partitioned, idempotent on traccar_position_id + fix_time)
       -> current_positions (only when fix_time is newer than current)
       -> trip detection (in the ingestion transaction; trips, trip_points, trip_events)
       -> Redis pub/sub -> FastAPI WS gateway -> authorized clients
       -> alert evaluation -> notifications (in-app, email, SMS, WhatsApp)
       -> trip builder (on demand + scheduled)
```

Details are in [GPS-INTEGRATION.md](GPS-INTEGRATION.md).

## 7. Background jobs (Celery)

| Job | Trigger | Notes |
|---|---|---|
| Traccar WebSocket consumer | Long-running worker | Reconnect with backoff; dedupe; store raw mapped positions |
| Device status sync | Periodic (e.g. 60 s) | Traccar device status/last update; offline detection |
| Trip detection | Phase 1: in the ingestion transaction | Gap validation; scheduled/on-demand builder and per-company thresholds pending |
| Alert evaluation | Overspeed, ignition and power-disconnect: on position ingestion. Offline and unusual stoppage: periodic worker `app.workers.alert_worker` (default 60 s). | Phase 1 evaluates `overspeed`, `ignition_on`, `ignition_off`, `power_disconnect`, `offline`,
`unusual_stoppage` and `emergency` (on position ingestion when an SOS alarm is reported) rules
with per-rule/vehicle cooldown. The offline scan also marks stale `current_positions.status` as
`offline`. New alerts are pushed to subscribed vehicles on `/ws/tracking` and create pending
notification records. Other types (geofence, device online) are pending |
| Notification dispatch | Pending notification records, periodic worker `app.workers.notification_worker` (default 15 s) | Writes one delivery log per attempt. `in_app` is marked sent; email, SMS and WhatsApp fail honestly until a provider is configured. No false "delivered" state |
| Report generation/export | On request/schedule | PDF and Excel stored in S3 (prod) or local exports (dev) |
| Retention/partition manager | Daily | Creates future position partitions, drops expired ones by policy |

## 8. Repository structure

```
backend/app/
  api/            Route modules (versioned under /api/v1)
  core/           Config, security, logging, database session/RLS context
  models/         SQLAlchemy 2 models
  schemas/        Pydantic request/response models
  repositories/   Tenant-scoped data access
  services/       Business logic (auth, vehicles, trips, alerts, geofences, reports)
  integrations/traccar/   REST client, devices, positions, events, websocket, reports, mappers
  workers/        Celery app and tasks
  permissions/    Permission catalog and dependency checks
  main.py         FastAPI app factory
frontend/src/
  components/ layouts/ pages/ features/<module>/ hooks/ services/ stores/ types/ utils/
deployment/
  docker/ nginx/ scripts/
docs/
```

## 9. Request flow example: live tracking

1. User logs in -> access token + refresh token (rotating, stored hashed server-side).
2. Browser opens `GET /api/v1/tracking/current` -> list of authorized vehicles' latest positions.
3. Browser opens `/ws/tracking` and sends the access token in the first auth message ->
   server authenticates, checks membership and registers the socket under the tenant and
   allowed vehicle IDs.
4. The WebSocket gateway polls `current_positions` for the subscribed tenant vehicles (in a
   tenant RLS session) and sends each change only to sockets allowed to see that vehicle.
   Redis pub/sub fan-out can replace polling when multiple API workers are introduced.
5. On permission change, company deactivation or token expiry, the server closes the socket.

## 10. Architectural decisions

| Decision | Reason |
|---|---|
| Single FastAPI modular monolith | Small team, clear boundaries, simple deployment; split only with evidence |
| Shared schema + RLS | Strong isolation without per-tenant schemas or databases |
| Two DB roles: `sajo_vts_owner` (migrations) and `sajo_vts_app` (runtime, RLS-enforced) | Separation of schema ownership and least-privilege runtime access |
| Traccar separate DB | Upstream upgrade safety and rule 5 |
| Monthly partitions for `positions` | Predictable retention and query performance |
| Composite tenant foreign keys | Database-level prevention of cross-tenant references |
| Redis for fan-out | Supports multiple API workers and Celery |
| Map tiles: OpenStreetMap-compatible | Low cost; production tile provider and usage policy to be chosen before pilot |

## 11. Open items tracked from Phase 0

- Install Docker Desktop, Redis, Traccar and PostGIS (deferred by user).
- Confirm GPS hardware details (see [HARDWARE-QUESTIONNAIRE.md](HARDWARE-QUESTIONNAIRE.md)).
- Confirm vocabulary of GPS position gap thresholds for trip detection before Phase 1 day 11.
- Decide production tile provider and usage limits.
