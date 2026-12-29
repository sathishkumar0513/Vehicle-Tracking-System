# SAJO VTS — Database Design

Database: `sajo_vts_db` (PostgreSQL 18, PostGIS required for spatial features).
Naming: snake_case, plural table names. All primary keys are UUID (`gen_random_uuid()`
from `pgcrypto`). All timestamps are `timestamptz` stored in UTC.

> Status: Phase 1 in progress. Migrations `0001_identity_tenancy` (identity, tenancy, roles,
> RLS), `0002_fleet` (vehicle categories, vehicles, GPS devices, device assignments,
> device health, RLS), `0003_tracking` (partitioned positions, current positions,
> device mapping functions, RLS), `0004_trips` (trips, trip points, trip events, RLS),
> `0005_alerts` (alert rules, alerts, RLS), `0006_alert_evaluation` (offline tenant lookup
> function, cooldown index), `0007_ws_alert_index` (alert poll index for the tracking
> WebSocket) and `0008_alert_notifications` (notifications, delivery logs, stoppage and
> power state columns, worker lookup functions, RLS), `0012_geofences` (geofences,
> geofence_states, RLS), `0013_rule_geofence_scope` (alert_rule_geofences, RLS) and
> `0014_rule_geofence_tenant_fks` (tenant-scoped foreign keys for rule geofence scope) are
> applied. PostGIS is installed, but the geofence module does
> not use it: shapes are stored in plain columns and JSONB, and inside/outside checks run
> in Python.

## 1. Roles and privileges

| Role | Use | Attributes |
|---|---|---|
| `postgres` | Local administration only | Superuser. Never used by the app. |
| `sajo_vts_owner` | Alembic migrations; owns all tables | LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOBYPASSRLS |
| `sajo_vts_app` | FastAPI runtime | LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOBYPASSRLS |

- `PUBLIC` has no CONNECT on the database and no CREATE on `public`.
- `sajo_vts_app` gets only `USAGE` on `public` plus DML on tables owned by `sajo_vts_owner`.
- Existing local role `sajo_app` belongs to another project and is not used by SAJO VTS.

## 2. Tenant isolation with Row-Level Security

Rules:

1. Every tenant-owned table has `tenant_id uuid NOT NULL REFERENCES companies(id)`.
2. RLS is **enabled** on every tenant-owned table. The runtime role `sajo_vts_app` is not the
   table owner and has no BYPASSRLS, so every runtime query is filtered. The owner role
   (`sajo_vts_owner`) bypasses policies and is used only for migrations, test setup and the
   bootstrap admin script. FORCE is not used, so owner-side maintenance stays possible;
   runtime isolation does not depend on it.
3. The policy compares `tenant_id` with `current_setting('app.tenant_id', true)::uuid`.
4. FastAPI sets all context values in one call inside the request transaction with
   `set_config(..., true)` (transaction-local): `app.tenant_id`, `app.user_id`,
   `app.is_platform_admin` (from the database row, never the token claim) and `app.login_email`
   (only while checking a login or inviting an existing user by email).
5. On connection return to the pool, transaction-local settings are cleared. The session
   wrapper runs `RESET app.tenant_id` as a second safety net.
6. Child tables use **composite foreign keys** `(tenant_id, parent_id)` pointing to a
   unique `(tenant_id, id)` on the parent. A child row cannot reference another tenant's
   parent even if application code is wrong.
7. Platform admin operations use dedicated service functions with their own audit rows.
   Normal app traffic never runs as `sajo_vts_owner`.

Example policy:

```sql
ALTER TABLE vehicles ENABLE ROW LEVEL SECURITY;

CREATE POLICY vehicles_tenant_isolation ON vehicles
  USING (tenant_id = app_current_tenant_id())
  WITH CHECK (tenant_id = app_current_tenant_id());
```

Policies use helper functions `app_current_tenant_id()`, `app_current_user_id()`,
`app_is_platform_admin()` and `app_login_email()` defined in migration 0001.

Append-only tables (`login_history`, `security_events`, `audit_logs`) allow INSERT and
scoped SELECT only. Application writers use plain INSERT without RETURNING, so recording a
failed login does not require SELECT visibility of the new row.

Membership, company status and role permissions are checked in FastAPI before SQLAlchemy
queries run. RLS then enforces the tenant boundary on every statement.

Automated tests must prove, for every tenant table, that a session with tenant A context
cannot `SELECT`, `INSERT`, `UPDATE` or `DELETE` tenant B rows.

## 3. Common column conventions

- `id uuid PRIMARY KEY DEFAULT gen_random_uuid()`
- `tenant_id uuid NOT NULL` on tenant-owned tables
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()` (trigger-managed)
- `deleted_at timestamptz NULL` for soft deletion of master records
- Unique business keys are unique per tenant, e.g. `UNIQUE (tenant_id, registration_number)`
- Nullable columns mean "not reported by the device" — never fill with fake values.

## 4. Table catalog

### 4.1 Identity and tenants

| Table | Purpose / key columns |
|---|---|
| `companies` | Tenant root: name, code, email, phone, address, status (`active`, `suspended`, `inactive`), timezone, `deleted_at` |
| `users` | Global identity: email (unique, citext/lower), password_hash (Argon2id), full_name, phone, is_active, last_login_at, failed_login_count, locked_until |
| `memberships` | User <-> company link: `tenant_id`, `user_id`, `role_id`, status, invited_by, joined_at. Unique `(tenant_id, user_id)` |
| `roles` | Role catalog: code, name, description, is_system. Includes the 5 product roles plus custom roles later |
| `permissions` | Granular permission catalog: code (`vehicles.read`), resource, action, description |
| `role_permissions` | Role <-> permission mapping. Unique `(role_id, permission_id)` |
| `user_vehicle_permissions` | Vehicle-level access restriction: `tenant_id`, `membership_id`/`user_id`, `vehicle_id`, access level (`view`, `manage`). Unique per user+vehicle |
| `company_settings` | One row per company: timezone, distance unit, speed unit, currency, alert defaults, retention overrides |
| `refresh_tokens` | Hashed refresh tokens: user_id, token_hash, expires_at, revoked_at, replaced_by, ip, user_agent. Supports rotation and revocation |

Notes:
- `roles`, `permissions`, `role_permissions` can hold global system rows (`tenant_id NULL`)
  and later tenant-defined roles (`tenant_id` set, RLS policy allows global or own rows).
- `companies` and `users` have no `tenant_id`; membership-derived policies apply to them
  (a user sees only companies where they have a membership, except platform admins).
- Platform super admins are flagged on `users` (`is_platform_admin`) or via a dedicated
  platform role. Every use is audit-logged.

### 4.2 Fleet

| Table | Purpose / key columns |
|---|---|
| `vehicle_categories` | Bus, Car, Van, Other: code, name, icon, default speed limit. Global or tenant rows |
| `vehicles` | `tenant_id`, registration_number, category_id, manufacturer, model, year, fuel_type, chassis_number, engine_number, registration_expiry, insurance_expiry, fitness_expiry, status, odometer_km, `deleted_at`. Unique `(tenant_id, registration_number)` |
| `gps_devices` | `tenant_id`, imei (15 digits, unique per tenant and globally in Traccar), protocol, manufacturer, model, firmware_version, sim_number, sim_operator, apn, traccar_device_id (unique), status, last_communication_at, `deleted_at` |
| `device_assignments` | History of device <-> vehicle links: `tenant_id`, device_id, vehicle_id, assigned_at, unassigned_at, assigned_by, reason. Only one active assignment per device/vehicle (partial unique index) |
| `device_health` | Periodic snapshots: device_id, recorded_at, online, last_communication_at, battery_voltage, external_power, gps_fix, satellites, signal_strength, raw |
| `drivers` | `tenant_id`, full_name, phone, licence_number, licence_expiry, status, `deleted_at`. Unique `(tenant_id, licence_number)` |
| `vehicle_driver_assignments` | `tenant_id`, vehicle_id, driver_id, assigned_from, assigned_to, is_primary, assigned_by. Overlap rules enforced in service layer |
| `vehicle_documents` | `tenant_id`, vehicle_id, document_type, file_key, expires_at, verified_at (supports "vehicle documents" requirement; access is tenant-scoped) |

### 4.3 Tracking

| Table | Purpose / key columns |
|---|---|
| `positions` | Historical GPS positions. **Partitioned monthly by `fix_time`** (range). Columns in section 5 |
| `current_positions` | Latest valid position per device: `tenant_id`, device_id (PK with tenant), vehicle_id, fix_time, lat/lon, speed, course, ignition, motion, external_power, status (`moving`, `stopped`, `offline`, `unknown`), stopped_since (start of the current stop run, NULL when not stopped), last_received_at, traccar_position_id |
| `trips` | `tenant_id`, vehicle_id, device_id, start_time, end_time, start_position_id, end_position_id, start_address, end_address, distance_km, duration_seconds, moving_seconds, stoppage_seconds, avg_speed_kmh, max_speed_kmh, status (`ongoing`, `completed`, `invalid`), detection_meta jsonb. `driver_id` is pending until the drivers table is added; addresses are stored but not filled yet |
| `trip_points` | `tenant_id`, trip_id, position_id, sequence, fix_time, lat/lon, speed, ignition. Unique `(trip_id, sequence)` and `(tenant_id, position_id)` |
| `trip_events` | `tenant_id`, trip_id, event_type (`start`, `end`, `stop`, `overspeed`, `gps_gap`, `ignition_on`, `ignition_off`), occurred_at, position_id, details jsonb. Phase 1 writes `start`, `end` and `gps_gap` |
| `vehicle_status_history` | `tenant_id`, vehicle_id, status, ignition, speed_kmh, changed_at, position_id, source |

### 4.4 Alerts and notifications

| Table | Purpose / key columns |
|---|---|
| `alert_rules` | `tenant_id`, name (unique per company among non-deleted rules, case-insensitive), description, alert_type (`overspeed`, `offline`, `ignition_on`, `ignition_off`, `geofence_entry`, `geofence_exit`, `power_disconnect`, `device_online`, `emergency`, `unusual_stoppage`), severity (`low`, `medium`, `high`, `critical`), vehicle_id (`NULL` = all vehicles), threshold jsonb, cooldown_seconds (0–604800), is_active, created_by, updated_by, `deleted_at`. Geofence scope for `geofence_entry` and `geofence_exit` rules is stored in `alert_rule_geofences` |
| `alert_rule_geofences` | Chosen geofences for a rule: `tenant_id`, rule_id, geofence_id. Primary key `(tenant_id, rule_id, geofence_id)`; FKs to `companies`, `alert_rules` and `geofences` on delete CASCADE; strict tenant RLS. No rows for a rule means all geofences. Rows are only allowed for `geofence_entry` and `geofence_exit` rules (checked in the API service) |
| `alerts` | `tenant_id`, vehicle_id, device_id, trip_id, rule_id, alert_type, severity, status (`open`, `acknowledged`, `resolved`), occurred_at, position_id (no FK: `positions` is partitioned by `fix_time`), message, details jsonb, acknowledged_by, acknowledged_at, resolved_by, resolved_at. `driver_id` and `geofence_id` are pending |
| `notifications` | One record per alert and channel: `tenant_id`, alert_id, channel (`in_app`, `email`, `sms`, `whatsapp`), status (`pending`, `sent`, `failed`), attempts, last_error, sent_at, created_at, updated_at. Unique `(tenant_id, alert_id, channel)` and `(tenant_id, id)`; composite tenant FK to `alerts`; strict tenant RLS |
| `notification_templates` | Planned (not created yet): `tenant_id NULL` for system templates, code, channel, subject, body template, language |
| `notification_delivery_logs` | One row per dispatch attempt: `tenant_id`, notification_id, channel, provider, attempt, status (`succeeded`, `failed`), provider_message_id, error, attempted_at, created_at. Unique `(tenant_id, notification_id, attempt)`; composite tenant FK to `notifications`; strict tenant RLS |

AIS-140 emergency messages to the government backend are handled separately from customer
notifications. They must never be suppressed or rerouted by customer alert rules.

### 4.5 Geofencing

| Table | Purpose / key columns |
|---|---|
| `geofences` | `id`, `tenant_id`, name, description, shape_type (`circle`, `polygon`; check constraint), center_latitude, center_longitude, radius_m (circle only), polygon jsonb (polygon only: array of `[latitude, longitude]` pairs, at least 3), vehicle_id (`NULL` = all vehicles, FK to `vehicles` on delete SET NULL), is_active, created_by (FK to `users` on delete SET NULL), created_at, updated_at, `deleted_at`. Soft delete sets `deleted_at` and `is_active` false. Shape rules are checked in the API schema; shape math runs in Python, not PostGIS |
| `geofence_states` | Last known inside/outside state per vehicle and geofence: `tenant_id`, vehicle_id, geofence_id, inside (boolean, default false), updated_at. Primary key `(tenant_id, vehicle_id, geofence_id)`; FKs to `companies`, `vehicles` and `geofences` on delete CASCADE. Geofence entry/exit events are stored as `alerts` rows (`alert_type` `geofence_entry` or `geofence_exit`) with `details` holding `geofence_id` and `geofence_name` |

Both geofence tables have tenant RLS (`tenant_id = app_current_tenant_id()`). Indexes: `geofences` has B-tree indexes on `tenant_id` and `vehicle_id`; `geofence_states` is keyed by `(tenant_id, vehicle_id, geofence_id)`.

### 4.6 Reporting

| Table | Purpose / key columns |
|---|---|
| `reports` | `tenant_id`, report_type (`daily_movement`, `trip_history`, `distance`, `idle_time`, `overspeed`, `geofence`, `driver_activity`, `offline_vehicles`, `device_health`, `fleet_utilization`), parameters jsonb, status, requested_by, started_at, completed_at, error_message |
| `report_schedules` | `tenant_id`, report_type, parameters, cron_expression, timezone, recipients jsonb, is_active, next_run_at, created_by |
| `report_exports` | `tenant_id`, report_id, format (`pdf`, `xlsx`), file_key (S3/local), file_size, expires_at, download_count |

### 4.7 SaaS

| Table | Purpose / key columns |
|---|---|
| `plans` | Platform-wide: code, name, max_vehicles, max_users, max_devices, features jsonb, monthly_price, annual_price, currency (`INR`), is_active |
| `subscriptions` | `tenant_id`, plan_id, status (`trial`, `active`, `past_due`, `cancelled`, `suspended`), started_at, current_period_start, current_period_end, trial_end, cancelled_at, limits override |
| `invoices` | `tenant_id`, subscription_id, invoice_number, period_start/end, amount_due, tax_amount, amount_paid, currency, status (`draft`, `issued`, `paid`, `void`), issued_at, due_at, paid_at, line_items jsonb |
| `payment_transactions` | `tenant_id`, invoice_id, provider, provider_transaction_id, amount, currency, status, method, paid_at, raw_response jsonb (masked) |

### 4.8 Auditing

| Table | Purpose / key columns |
|---|---|
| `audit_logs` | `tenant_id` (nullable for platform actions), actor_user_id, action, resource_type, resource_id, before jsonb, after jsonb, ip_address, user_agent, request_id, created_at. Append-only |
| `login_history` | `tenant_id NULL`, user_id NULL, email_attempted, result (`success`, `failed`), failure_reason, ip_address, user_agent, created_at |
| `security_events` | `tenant_id NULL`, event_type (rate limit hit, refresh token reuse, RLS violation attempt, permission denial, account lockout), severity, user_id, details jsonb, ip_address, created_at. Append-only |

## 5. `positions` table (partitioned)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid | Part of composite PK with `fix_time` (partition key) |
| `tenant_id` | uuid NOT NULL | RLS |
| `device_id` | uuid NOT NULL | Composite FK `(tenant_id, device_id)` -> `gps_devices(tenant_id, id)` |
| `vehicle_id` | uuid NULL | Vehicle at the time of the fix, when assigned |
| `traccar_position_id` | bigint NOT NULL | Traccar position ID (required); used for idempotency |
| `source` | text NOT NULL DEFAULT 'traccar' | Origin of data |
| `fix_time` | timestamptz NOT NULL | Time reported by device/Traccar (UTC) |
| `received_at` | timestamptz NOT NULL DEFAULT now() | Time SAJO stored it |
| `latitude` | double precision NOT NULL | CHECK between -90 and 90 |
| `longitude` | double precision NOT NULL | CHECK between -180 and 180 |
| `geom` | geography(Point, 4326) | Deferred until PostGIS is installed; lat/lon are stored now |
| `speed` | double precision NULL | Normalized km/h; NULL if not reported |
| `course` | double precision NULL | Degrees 0–359.99 if valid |
| `altitude` | double precision NULL | Metres |
| `accuracy` | double precision NULL | Metres, when reported |
| `ignition` | boolean NULL | NULL = unreported |
| `motion` | boolean NULL | NULL = unreported |
| `battery_voltage` | double precision NULL | Volts |
| `external_power` | boolean NULL | External power present |
| `attributes` | jsonb NOT NULL DEFAULT '{}' | Raw protocol attributes, minimal filtered set |
| `created_at` | timestamptz NOT NULL DEFAULT now() | |

Partitioning and retention:

- Monthly range partitions on `fix_time`. Migration `0003_tracking` creates partitions for
  the previous month, the current month and the next two months, plus a `positions_default`
  partition so an unexpected date does not fail ingestion. A maintenance worker that
  creates future partitions (splitting the default partition first) and drops expired
  partitions is still pending.
- Unique `(tenant_id, device_id, traccar_position_id, fix_time)` is enforced per partition
  for idempotency. Exact duplicate fixes are ignored.
- Out-of-order handling: historical inserts are accepted when valid; `current_positions`
  updates only if the new `fix_time` is newer than the stored one.
- Invalid rows (out-of-range lat/lon, missing fix time, fix time too far in the future) are
  rejected and logged, never stored as positions.

## 6. Key relationships

```
companies 1---* memberships *---1 users
companies 1---* vehicles 1---* device_assignments *---1 gps_devices
vehicles  1---* vehicle_driver_assignments *---1 drivers
companies 1---* vehicles 1---* positions (partitioned)
vehicles  1---* trips 1---* trip_points
vehicles  1---* alerts *---1 alert_rules
companies 1---* alert_rules 1---* alert_rule_geofences *---1 geofences
companies 1---* geofences 1---* geofence_states *---1 vehicles
companies 1---* subscriptions *---1 plans 1---* invoices 1---* payment_transactions
```

Mermaid ER (core tracked subset, matching the supplied diagram):

```mermaid
erDiagram
    COMPANIES ||--o{ MEMBERSHIPS : has
    USERS ||--o{ MEMBERSHIPS : belongs
    COMPANIES ||--o{ GEOS : geofences
    COMPANIES ||--o{ GPS_DEVICES : registers
    COMPANIES ||--o{ VEHICLES : owns
    COMPANIES ||--o{ ALERTS : receives
    VEHICLES ||--o{ DEVICE_ASSIGNMENTS : "device assignment"
    GPS_DEVICES ||--o{ DEVICE_ASSIGNMENTS : assigned
    VEHICLES ||--o{ POSITIONS : sends
    VEHICLES ||--o{ TRIPS : completes
    TRIPS ||--o{ TRIP_POINTS : contains
    VEHICLES ||--o{ VEHICLE_DRIVER_ASSIGNMENTS : assigned
    DRIVERS ||--o{ VEHICLE_DRIVER_ASSIGNMENTS : drives
```

## 7. Indexing strategy

- All tenant tables: index leading with `tenant_id`.
- `positions`: `(tenant_id, device_id, fix_time DESC)`; GiST on `geom`.
- `current_positions`: PK `(tenant_id, device_id)`; index `(tenant_id, vehicle_id)`.
- `trips`: `(tenant_id, vehicle_id, start_time DESC)`; `(tenant_id, status)`.
- `alerts`: `(tenant_id, status, occurred_at DESC)`; `(tenant_id, vehicle_id, occurred_at DESC)`;
  `(tenant_id, rule_id, vehicle_id, occurred_at DESC)` for cooldown checks;
  `(tenant_id, vehicle_id, created_at)` for tracking WebSocket alert polling.
- `geofences`: `(tenant_id)`, `(vehicle_id)`; `geofence_states`: PK `(tenant_id, vehicle_id, geofence_id)`.
- `alert_rule_geofences`: PK `(tenant_id, rule_id, geofence_id)` (covers rule lookups).
- Geofence events are read from `alerts` by `alert_type` (`geofence_entry`, `geofence_exit`),
  ordered by `(occurred_at DESC, id DESC)`.
- `audit_logs`: `(tenant_id, created_at DESC)`; `(tenant_id, resource_type, resource_id)`.
- Foreign keys are always indexed.

## 8. Migrations

- Alembic revisions live in `backend/migrations/`.
- The migration connection uses `DATABASE_URL_MIGRATIONS` (`sajo_vts_owner`).
- Never edit or delete applied revisions. Add a new revision instead.
- Phase 1 revision order: extensions -> identity/tenants -> fleet -> tracking partitions ->
  alerts -> geofencing -> reporting -> SaaS -> auditing -> RLS policies -> seed data
  (roles, permissions, categories, plans).
- RLS policies are created in the same migration as each table, not later.
- Migrations 0001, 0002, 0003, 0004, 0005, 0006, 0007 and 0008 are applied. RLS coverage lives in
  `backend/tests/test_rls.py`; position and current-position isolation is covered in
  `backend/tests/test_ingestion.py`; trip isolation and detection are covered in
  `backend/tests/test_trips.py`; alert tables, rules and workflow are covered in
  `backend/tests/test_alerts.py`; automatic overspeed, offline, stoppage, ignition and
  power evaluation is covered in `backend/tests/test_alert_evaluation.py`; notification
  records, delivery logs, worker and RLS are covered in
  `backend/tests/test_alert_notifications.py`.
- `0002_fleet` notes: `vehicles` and `gps_devices` have a global/per-tenant partial unique
  index on active rows only (archived rows free the registration number or IMEI).
  `device_assignments` uses a partial unique index to allow only one active assignment per
  device and per vehicle, and composite `(tenant_id, device_id)` / `(tenant_id, vehicle_id)`
  foreign keys to `gps_devices` and `vehicles` so cross-tenant links fail at the database.
  Fleet tables use strict tenant RLS: `tenant_id = app_current_tenant_id()` for all commands.
  `vehicle_categories` is a global, read-only catalog for the runtime role.
- `0003_tracking` notes: `positions` is range-partitioned by `fix_time` (PK `(id, fix_time)`,
  unique `(tenant_id, device_id, traccar_position_id, fix_time)` for deduplication) and
  `current_positions` has PK `(tenant_id, device_id)`. Both use strict tenant RLS and
  composite tenant FKs; `positions.vehicle_id` / `current_positions.vehicle_id` are NULL
  when the device is not assigned. Two `SECURITY DEFINER` functions owned by the migration
  owner map a Traccar device ID or IMEI to `(device_id, tenant_id, device_status)` for the
  ingestion worker, which has no tenant context while reading Traccar. They filter archived
  devices and expose no other columns. `EXECUTE` is revoked from `PUBLIC` and granted only
  to `sajo_vts_app`. RLS is enabled on the `positions` parent and on every partition
  (including `positions_default`), so direct partition reads are also tenant-filtered.
  Any partition added later must enable RLS and add the same tenant policy.
- `0004_trips` notes: creates `trips`, `trip_points` and `trip_events` with strict tenant
  RLS and composite tenant FKs (`vehicles`, `gps_devices`, `trips`). A unique partial index
  `uq_trips_ongoing_vehicle` allows at most one `ongoing` trip per vehicle. `trips.driver_id`
  is deferred until the drivers table exists. `start_address` / `end_address` exist but are
  not populated (no geocoder yet). Detection thresholds are fixed in application code.
- `0005_alerts` notes: creates `alert_rules` and `alerts` with strict tenant RLS and
  composite tenant FKs (`vehicles`, `gps_devices`, `trips`, `alert_rules`). Actor columns
  (`created_by`, `updated_by`, `acknowledged_by`, `resolved_by`) reference `users(id)` with
  `ON DELETE SET NULL`. Rule names are unique per company among non-deleted rules through
  a partial unique index on `(tenant_id, lower(name)) WHERE deleted_at IS NULL`; deleted
  rules stay in the table so alerts keep their `rule_id`. `alerts` has no `deleted_at`
  (history rows).
- `0006_alert_evaluation` notes: adds index
  `ix_alerts_tenant_rule_vehicle_occurred` for per-rule/vehicle cooldown checks and the
  `SECURITY DEFINER` function `app_list_offline_rule_tenants()`, which returns only the
  `tenant_id` values of active companies (not deleted) that have an active, non-deleted
  `offline` rule. The offline worker calls it without tenant context, then evaluates each
  company in its own tenant-RLS transaction with a transaction advisory lock per tenant.
  `EXECUTE` is revoked from `PUBLIC` and granted only to `sajo_vts_app`. No table schema
  changes.
- `0007_ws_alert_index` notes: adds index `ix_alerts_tenant_vehicle_created` on
  `(tenant_id, vehicle_id, created_at)` for new-alert polling in `/ws/tracking`. No table
  or RLS changes.

## 9. Deletion and retention policy

- Master records (vehicles, devices, drivers, geofences, users, companies): soft delete.
- History (positions, trips, trip_points, alerts, audit_logs): not soft-deleted.
- `geofence_states` is current state, not history: rows are updated in place and are not
  soft-deleted.
- Audit and security logs: retained per policy (minimum 180 days to be confirmed).
- Positions: dropped by partition after `POSITIONS_RETENTION_DAYS`.
- Company deactivation preserves data; physical purge needs an explicit, audited workflow.
