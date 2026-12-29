# SAJO VTS — API Contract

Base URL: `/api/v1` (implemented in phases).
WebSocket: `/ws/tracking` (implemented).

**Implemented now (Phase 1):** health, `/auth/login`, `/auth/refresh`, `/auth/logout`,
`/auth/me`, `/companies` (list, create, get, patch, activate, deactivate),
`/company/settings`, `/users` (list, invite, update, remove), `/roles`,
`/vehicle-categories`, `/vehicles` (list, create, get, patch, archive), `/devices`
(list, register, get, patch), `/devices/{id}/assign`, `/devices/{id}/unassign`,
`/devices/{id}/assignments`, `/devices/{id}/health`, `/devices/{id}/sync`,
`/tracking/current`, `/tracking/positions`, `/tracking/route`, `/tracking/trips`,
`/trips`, `/trips/{id}`, `/alerts`, `/alerts/{id}`, `/alerts/{id}/acknowledge`,
`/alerts/{id}/resolve`, `/alerts/{id}/notifications`, `/alerts/rules` (list, create, get,
patch, delete) and the WebSocket `/ws/tracking`.
Vehicle documents, vehicle-level user permissions, drivers, geofences, reports and
subscription endpoints arrive in later increments. Trip driver, start/end addresses,
stop/overspeed/ignition events and per-company trip settings are pending. Automatic
alert evaluation is implemented for `overspeed`, `ignition_on`, `ignition_off` and
`power_disconnect` (on position ingestion), and for `offline` and `unusual_stoppage`
(periodic worker). Other alert types are pending.
Error responses use the shape below; validation failures return 422 with `validation_error`.

## 1. Conventions

- JSON request and response bodies. UTF-8. Snake_case field names.
- Timestamps are ISO 8601 UTC (`2026-12-24T10:15:30Z`).
- Authentication: `Authorization: Bearer <access_token>` on every endpoint except
  `/auth/login`, `/auth/refresh` and `/health`.
- Tenant: derived from the authenticated user's membership. A company ID sent in the body
  or query is treated as a request and must match a membership. A user with several
  companies selects one explicitly; access is verified for that company.
- Pagination: `?page=1&page_size=25` (max 100). Response: `items`, `total`, `page`, `page_size`.
- Filtering: `?from=&to=` with ISO timestamps; `?search=` where listed.
- Error shape:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Human-readable summary.",
    "details": [{"field": "registration_number", "issue": "Already exists"}],
    "request_id": "..."
  }
}
```

Status codes: 200/201 success, 204 no content, 400 bad request, 401 unauthenticated,
403 forbidden (permission or tenant), 404 not found (also used to hide other tenants'
resources), 409 conflict, 422 validation error, 429 rate limited, 500 server error.

Security: no endpoint returns Traccar hostnames, credentials, tokens or raw Traccar
payloads with internal data. Cross-tenant IDs return 404 or 403, never another tenant's data.

## 2. Authentication

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/login` | Email + password. Returns access token, refresh token (rotating). Rate limited. |
| POST | `/auth/refresh` | Rotate refresh token; reuse of an old token revokes the family. |
| POST | `/auth/logout` | Revoke current refresh token family. |
| GET | `/auth/me` | Current user, memberships, active company, role and permissions. |
| POST | `/auth/password/forgot` | Request password reset (Phase 1, provider TBD). |
| POST | `/auth/password/reset` | Complete reset with one-time token. |

Token placement: access token in memory (Zustand) or short-lived; refresh token in a
secure, HttpOnly, SameSite cookie or secure storage per deployment decision. All attempts
are written to `login_history`; failures and lockouts to `security_events`.

Implemented behaviour: Argon2id hashes; 15-minute access tokens; refresh tokens stored
hashed as `<user_id>.<secret>` and rotated on every refresh; reuse of a rotated token
revokes the token family (401 `refresh_token_reused`); failed logins lock the account
(429 `account_locked`) after `LOGIN_MAX_FAILED_ATTEMPTS`; per-IP limit uses an in-process
limiter until Redis is installed.

`POST /companies` accepts an optional `admin` object to create the first Company Admin in
the same transaction. Company codes are lowercase slugs (auto-generated when omitted).
`POST /users/invite` requires `full_name` and `password` for a new user and only accepts
`company_admin`, `fleet_manager`, `dispatcher` or `viewer`.

## 3. Health

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` (no prefix) | Liveness probe. Implemented in Phase 0. |
| GET | `/api/v1/health` | Versioned health status. Implemented in Phase 0. |

## 4. Companies and platform administration

| Method | Path | Permission |
|---|---|---|
| GET | `/companies` | Platform admin: list companies. Company user: own company only. |
| POST | `/companies` | Platform admin: create company with first Company Admin. |
| GET | `/companies/{id}` | Platform admin or member of that company. |
| PATCH | `/companies/{id}` | Platform admin or `company.manage`. |
| POST | `/companies/{id}/activate` / `/deactivate` | Platform admin, audited. |
| GET/PATCH | `/company/settings` | Company Admin. |
| GET | `/platform/health` | Platform admin. |

## 5. Users and permissions

| Method | Path | Purpose |
|---|---|---|
| GET | `/users` | List company members. |
| POST | `/users/invite` | Invite user to company with a role. |
| PATCH | `/users/{id}` | Update profile or membership status. |
| DELETE | `/users/{id}` | Remove membership (soft). |
| GET | `/roles` | System roles + permissions catalog. |
| PUT | `/users/{id}/vehicle-permissions` | Set vehicle-level view/manage access. |

## 6. Vehicles

| Method | Path | Purpose |
|---|---|---|
| GET | `/vehicles` | List (search, category, status, pagination). |
| POST | `/vehicles` | Create. Validates registration uniqueness per company. |
| GET | `/vehicles/{id}` | Detail with device, driver and document summaries. |
| PATCH | `/vehicles/{id}` | Update. |
| DELETE | `/vehicles/{id}` | Archive (soft delete). 409 `active_device_assignment` if a device is still assigned. |
| GET/POST/DELETE | `/vehicles/{id}/documents` | Pending: document upload is not implemented yet. |
| GET | `/vehicle-categories` | List global categories: `bus`, `car`, `van`, `other`. |

Vehicle behaviour implemented now:
- Registration numbers are normalized to uppercase without spaces or hyphens (`KA01AB1234`).
  Uniqueness is per company among non-archived vehicles. Archived vehicles free the number.
- `category` is a category code (`bus`, `car`, `van`, `other`); unknown codes return 400
  `invalid_category`. `fuel_type` accepts `petrol`, `diesel`, `cng`, `lpg`, `electric`,
  `hybrid`, `other`. `status` accepts `active`, `inactive`, `maintenance`.
- List pagination: `?page=&page_size=&search=&category=&status=`. Response:
  `{items, total, page, page_size}`. Each item includes `assigned_device` when a GPS device is
  currently assigned.

## 7. GPS devices

| Method | Path | Purpose |
|---|---|---|
| GET | `/devices` | List devices with vehicle assignment and health. |
| POST | `/devices` | Register IMEI, protocol, manufacturer, model, firmware. Registers in Traccar server-side. |
| GET | `/devices/{id}` | Detail. |
| PATCH | `/devices/{id}` | Update metadata. |
| POST | `/devices/{id}/assign` | Assign to a vehicle (same tenant only). |
| POST | `/devices/{id}/unassign` | Close active assignment; keeps history. |
| GET | `/devices/{id}/assignments` | Assignment history (active assignment first). |
| GET | `/devices/{id}/health` | `{latest, recent}` health snapshots (still empty; health snapshot ingestion is pending). |
| POST | `/devices/{id}/sync` | `devices.manage`: link an existing local device to Traccar (create or reuse by IMEI). |

Device behaviour implemented now:
- IMEI must be 15 digits (spaces and hyphens are stripped). IMEI is immutable after
  registration and unique across active devices on the whole platform; a duplicate returns 409
  `imei_exists` (including when another company owns it).
- `protocol` accepts `gt06`, `ais140`, `other`. `status` accepts `active`, `inactive`, `faulty`.
  Optional fields: manufacturer, model, firmware_version, sim_number, sim_operator, apn.
- Assign requires `devices.assign`, an active device and an archived-free vehicle. One active
  device per vehicle and one active vehicle per device (409 `device_already_assigned`,
  `vehicle_has_device` or `device_not_active`). Unassign returns 204 or 404 `not_assigned`.
  Assigning moves the device's current position to the new vehicle; unassigning removes the
  vehicle link (history keeps the vehicle at the time of each fix).
- Traccar registration: when `TRACCAR_ENABLED=true`, `POST /devices` creates the Traccar
  device (`name = "SAJO <imei>"`, `uniqueId = imei`) before saving locally and stores
  `traccar_device_id`. If Traccar returns a duplicate IMEI (409, or 400 mentioning
  "unique"), the existing Traccar device is looked up and linked. If Traccar fails or
  rejects credentials, the API returns 502 `traccar_error` and stores no local device.
  When `TRACCAR_ENABLED=false`, registration stays local and `traccar_registered` is `false`.
- `POST /devices/{id}/sync` creates or links the Traccar device for an existing local
  device (needs `devices.manage`). Returns 503 `traccar_disabled` when the integration is
  off, 502 `traccar_error` on Traccar failure, 409 `traccar_device_conflict` if the Traccar
  device is already linked to another local device. Calling it again returns the device
  without a second Traccar call. Each link writes a `device.traccar_sync` audit row.
- Every create, update, assign, unassign, archive and successful Traccar sync writes an
  `audit_logs` row.

## 8. Tracking

| Method | Path | Status | Purpose |
|---|---|---|---|
| GET | `/tracking/current` | Implemented | Latest positions per active vehicle. |
| GET | `/tracking/positions` | Implemented | Historical positions (`vehicle_id` or `device_id`, `from`, `to`, pagination). |
| GET | `/tracking/route` | Implemented | Simplified route polyline for one vehicle and time range. |
| GET | `/tracking/trips` | Implemented | Trip list. Same handler, filters and response as `/trips`. |
| WS | `/ws/tracking` | Implemented | Live position updates. See section 13. |

Tracking behaviour implemented now:
- All three read routes need `tracking.read`. Every company role has it. A platform admin
  has only platform permissions, so these routes return 403 `forbidden` without a company
  membership.
- `/tracking/current`: optional `vehicle_id` and `status` (`moving`, `stopped`, `offline`,
  `unknown`). Returns a list of `{vehicle_id, registration_number, category_code,
  device_id, fix_time, latitude, longitude, speed_kmh, course, ignition, motion, status,
  last_received_at}` sorted by registration number. Only vehicles with an active
  assignment and a stored current position are returned. An unknown or other-company
  `vehicle_id` returns 404. The stored `status` is returned as-is; marking a device
  `offline` by position age is pending.
- `/tracking/positions`: `from` and `to` are required. `to` must be later than `from`; the
  range may not exceed 31 days. Provide `vehicle_id` or `device_id` (or both); otherwise
  400 `scope_required`. Both bounds are inclusive. Newest fix first. Response is
  `{items, total, page, page_size}`; default `page_size=100`, max 500. Each item is
  `{id, device_id, vehicle_id, fix_time, received_at, latitude, longitude, speed_kmh,
  course, altitude, accuracy, ignition, motion, battery_voltage, external_power, source}`.
  Raw attributes and Traccar IDs are not exposed. Archived or other-company vehicles and
  devices return 404. Positions taken before a device was assigned have `vehicle_id: null`.
- `/tracking/route`: `vehicle_id`, `from`, `to` are required; range may not exceed 7 days.
  Returns `{vehicle_id, registration_number, from, to, raw_point_count, point_count,
  points}`. Consecutive duplicate coordinates are removed, then the line is simplified
  with Douglas-Peucker (10 m tolerance). Points are oldest first and contain
  `{fix_time, latitude, longitude, speed_kmh, course, ignition}`. GPS gaps are not filled;
  straight lines between stored fixes may cross a gap. Trips record a `gps_gap` event and
  do not add distance across a gap.
- `/tracking/trips` is an alias of `/trips` (same filters, pagination and response).
- Current positions follow assignment changes: assigning a device attaches its latest
  position to the new vehicle; unassigning removes the vehicle link. Historical positions
  keep the vehicle that was assigned at the time of the fix.
- Range errors return 400 `invalid_time_range`. Naive datetimes are treated as UTC.

## 9. Trips, drivers, geofences

| Method | Path | Status | Purpose |
|---|---|---|---|
| GET | `/trips` | Implemented | List trips with filters. |
| GET | `/trips/{id}` | Implemented | Trip detail with points and events. |
| GET | `/drivers` | Implemented | List drivers (search, status, pagination). |
| POST | `/drivers` | Implemented | Create driver. |
| GET | `/drivers/{id}` | Implemented | Driver detail. |
| PATCH | `/drivers/{id}` | Implemented | Update driver. |
| DELETE | `/drivers/{id}` | Implemented | Archive driver (soft delete). |
| POST | `/drivers/{id}/assign` | Pending | Assign driver to vehicle. |
| GET | `/geofences` | Implemented | List geofences (optional `vehicle_id`, pagination). |
| POST | `/geofences` | Implemented | Create circular or polygon geofence. |
| GET | `/geofences/{id}` | Implemented | Geofence detail. |
| PATCH | `/geofences/{id}` | Implemented | Update shape, name, assignment or active flag. |
| DELETE | `/geofences/{id}` | Implemented | Soft delete (sets `deleted_at` and `is_active` false). Returns 409 `geofence_in_use` when an alert rule still uses it. |
| GET | `/geofences/events` | Implemented | List geofence entry/exit alerts. |

Geofence behaviour implemented now:
- Routes need `geofences.read` (GET) or `geofences.manage` (POST, PATCH, DELETE).
  Unknown, other-company and deleted geofences return 404 `not_found`.
- `shape_type` is `circle` or `polygon`. Circle needs `center_latitude`,
  `center_longitude` and `radius_m` (greater than 0). Polygon needs `polygon` as a JSON
  array of at least 3 `[latitude, longitude]` pairs. Invalid shapes or a wrong
  `shape_type` return 422 `validation_error`. The columns for the other shape may be
  empty.
- `vehicle_id` is optional (`null` = all vehicles). An unknown, other-company or deleted
  vehicle ID returns 404 `not_found`. `GET /geofences` with `vehicle_id` returns
  geofences for that vehicle plus global geofences (`vehicle_id` null). Newest
  `created_at` first; response is `{items, total, page, page_size}`.
- `POST /geofences` returns 201 with `{id, name, description, shape_type,
  center_latitude, center_longitude, radius_m, polygon, vehicle_id, is_active,
  created_at, updated_at}`. PATCH updates only the fields sent. Description and
  `vehicle_id` cannot be cleared back to null by PATCH.
- `GET /geofences/events` lists only `geofence_entry` and `geofence_exit` alerts, with the
  same item fields as `GET /alerts`. Filters: `status` (`open`, `acknowledged`,
  `resolved`), `vehicle_id`, `from`/`to` on `occurred_at` (inclusive; naive datetimes are
  UTC), `page` (default 1) and `page_size` (default 25, max 100). Newest `occurred_at`
  first. An invalid status returns 400 `invalid_status`; `to` not later than `from`
  returns 400 `invalid_time_range`; an unknown or other-company vehicle returns 404
  `not_found`; bad paging returns 422. Response is `{items, total, page, page_size}`.
- Entry and exit alerts are created during position ingestion. When a fix changes the
  vehicle's inside/outside state for a geofence, an alert is created for each active
  rule of the matching type (`geofence_entry` or `geofence_exit`) that applies to the
  vehicle. The rule cooldown applies per rule, vehicle and geofence. The last known state is stored
  per vehicle and geofence in `geofence_states`. A first fix inside a geofence creates an
  entry alert. Inactive geofences and deleted geofences are skipped.
- Alert rule scope and geofence state: a scoped rule keeps its geofences when one is set
  inactive. Rule reads list it in `inactive_geofence_ids`, and the UI marks it as inactive.
  The rule creates no alerts for an inactive geofence until the geofence is active again.
  `DELETE /geofences/{id}` returns 409 `geofence_in_use` when a non-deleted alert rule
  still uses the geofence. Remove it from the rule before deleting the geofence. This
  prevents a scoped rule from pointing at a deleted geofence or becoming unscoped. If a
  stored scope still points at a soft-deleted geofence, rule reads list it in
  `deleted_geofence_ids`, and evaluation skips it; a rule whose stored scope has only
  deleted geofences matches no geofences.
- Shape checks run in Python: great-circle distance for circles and ray casting for
  polygons.

Trip behaviour implemented now:
- Both trip routes need `trips.read`. Every company role has it. A platform admin has only
  platform permissions, so these routes return 403 `forbidden` without a company
  membership. Unknown, other-company or deleted trips return 404 `not_found`.
- `GET /trips`: filters are `vehicle_id`, `status` (`ongoing`, `completed`, `invalid`,
  case-insensitive), and `from`/`to` on `start_time` (inclusive; naive datetimes are UTC).
  `from` and `to` are optional. An invalid status returns 400 `invalid_status`. `to` must be
  later than `from`, else 400 `invalid_time_range`. Unknown or other-company `vehicle_id`
  returns 404; archived vehicles keep their trips and are accepted as a filter. Pagination
  uses `page` (default 1) and `page_size` (default 25, max 100). Newest `start_time` first.
  Response is `{items, total, page, page_size}`.
- Each list item has `{id, vehicle_id, registration_number, device_id, status, start_time,
  end_time, start_position_id, end_position_id, start_address, end_address, distance_km,
  duration_seconds, moving_seconds, stoppage_seconds, avg_speed_kmh, max_speed_kmh,
  created_at, updated_at}`. `end_*`, duration and speeds are `null` while a trip is ongoing.
- `GET /trips/{id}` returns the same fields plus `points` (oldest first: `{id, sequence,
  position_id, fix_time, latitude, longitude, speed_kmh, ignition}`) and `events` (`{id,
  event_type, occurred_at, position_id, details}`).
- Detection rules (fixed in code for Phase 1): a trip starts on ignition ON, speed above
  3 km/h, or reported motion. It ends on ignition OFF (`ignition_off`), or after the
  vehicle stays stationary (speed at or below 1 km/h or motion false) for 5 minutes
  (`stopped`). Unassigning the device closes the ongoing trip with `device_unassigned`.
- A fix gap above 5 minutes, or a jump implying more than 200 km/h, closes the trip with
  reason `gps_gap`, adds a `gps_gap` event to that trip and lets the next qualifying fix
  start a new trip. No distance is added across the gap.
- Distance is the sum of great-circle segments between consecutive fixes. Moving time
  counts intervals where the previous fix speed was above 3 km/h; all other intervals are
  stoppage. `avg_speed_kmh` is distance divided by moving time; `max_speed_kmh` is the
  highest reported fix speed. Trips shorter than 0.2 km get status `invalid`.
- Trip detection runs inside the position ingestion transaction. Only newer fixes of an
  assigned device are processed; unassigned devices create no trips.
- Pending: `driver_id`, start/end addresses, `stop`/`overspeed`/`ignition_on`/
  `ignition_off` events, and per-company detection thresholds.

## 10. Alerts and notifications

| Method | Path | Status | Purpose |
|---|---|---|---|
| GET | `/alerts` | Implemented | List alerts (`status`, `type`, `vehicle_id`, `from`, `to`, pagination). |
| GET | `/alerts/{id}` | Implemented | Alert detail. |
| POST | `/alerts/{id}/acknowledge` | Implemented | Acknowledge an open alert. |
| POST | `/alerts/{id}/resolve` | Implemented | Resolve an open or acknowledged alert. |
| GET | `/alerts/{id}/notifications` | Implemented | Notification records and delivery logs for an alert. |
| GET | `/alerts/rules` | Implemented | List rules (`type`, `is_active`, `vehicle_id`, pagination). |
| POST | `/alerts/rules` | Implemented | Create rule with thresholds. |
| GET | `/alerts/rules/{id}` | Implemented | Rule detail. |
| PATCH | `/alerts/rules/{id}` | Implemented | Update thresholds, scope, active state. |
| DELETE | `/alerts/rules/{id}` | Implemented | Soft delete rule (also sets `is_active` false). |
| GET | `/notifications` | Pending | Company-wide in-app notification inbox. |
| POST | `/notifications/{id}/read` | Pending | Mark read. |

Alert behaviour implemented now:
- Automatic evaluation (no endpoint creates alerts directly):
  - `overspeed` runs during position ingestion for each newer fix of an assigned device
    (duplicates, older fixes and unassigned devices are skipped). A rule fires when the
    reported speed in km/h is greater than its `speed_kmh` threshold; equal speed does
    not fire. `occurred_at` is the fix time, `position_id` is the fix, `trip_id` is the
    ongoing trip if one exists, and `device_id` is the reporting device. `details` is
    `{"speed_kmh": ..., "threshold_kmh": ...}`. A failed evaluation is logged and does
    not lose the position or trip.
  - `offline` runs in `.venv/Scripts/python -m app.workers.alert_worker` every
    `ALERT_OFFLINE_SCAN_SECONDS` (default 60 s). Each active company with an active
    `offline` rule is processed in its own tenant-RLS transaction; a per-tenant
    transaction lock skips a company that another scan is handling. Devices must be
    active, assigned to a non-archived vehicle and have communicated at least once. A
    rule fires when `now - last_communication_at >= offline_minutes`. `occurred_at` is
    `last_communication_at + offline_minutes`; `position_id` and `trip_id` are null;
    `details` is `{"offline_minutes": ..., "last_communication_at": "...Z"}`. One alert
    is created per offline episode; a device that reports again can alert again in a new
    episode. Deactivated or suspended companies and inactive or deleted rules are
    skipped. When any matching active offline rule threshold is reached, the worker also
    sets `current_positions.status` to `offline` for the device, unless a newer fix
    already arrived. The next ingested fix restores the derived movement status. A
    device with no applicable offline rule is not marked offline.
  - `unusual_stoppage` runs in the same worker loop every
    `ALERT_OFFLINE_SCAN_SECONDS` (default 60 s). Each active company with an active
    `unusual_stoppage` rule is processed in its own tenant-RLS transaction with a
    per-tenant transaction lock. `current_positions.stopped_since` is the start of the
    current stop run: the first stopped fix sets it, later stopped fixes keep it, and a
    moving or unknown fix clears it. A rule fires when
    `now - stopped_since >= stoppage_minutes`. `occurred_at` is
    `stopped_since + stoppage_minutes`; `position_id` and `trip_id` are null; `details`
    is `{"stoppage_minutes": ..., "stopped_since": "...Z"}`. Unassigned devices, archived
    vehicles, inactive or deleted devices and deactivated companies are skipped.
  - `ignition_on`, `ignition_off` and `power_disconnect` run during position ingestion
    for each newer fix of an assigned device. They compare the new fix with the previous
    stored state in `current_positions`: `ignition_on` needs previous ignition `false`
    and new ignition `true`; `ignition_off` needs previous ignition `true` and new
    `false`; `power_disconnect` needs previous external power `true` and new `false`.
    The first fix for a device, missing values and repeated states create no alert.
    `occurred_at` is the fix time, `position_id` is the fix, `trip_id` is the ongoing trip
    if one exists, and `details` is `{"ignition": true|false}` or
    `{"external_power": false}`.
  - Every matching active rule is evaluated: rules with `vehicle_id: null` apply to all
    vehicles, and a vehicle-scoped rule applies only to that vehicle. `severity` is copied
    from the rule when the alert is created.
  - Cooldown is per rule and vehicle. A new alert is suppressed when an alert for the
    same rule and vehicle already exists with `occurred_at` at or after
    `candidate occurred_at - cooldown_seconds`. With `cooldown_seconds: 0`, each
    qualifying overspeed fix alerts and each offline episode alerts once.
  - Automatic alerts start as `open`, have no acknowledgement or resolution fields, and
    write no audit row because there is no user actor.
  - Every new automatic alert creates one pending notification record per channel in
    `ALERT_NOTIFICATION_CHANNELS` (default `in_app`) in the same transaction. The
    notification worker `.venv/Scripts/python -m app.workers.notification_worker`
    (every `NOTIFICATION_SCAN_SECONDS`, default 15 s) dispatches pending records per
    active company under tenant RLS and writes one delivery log per attempt. `in_app`
    attempts are logged as succeeded and the notification becomes `sent` with `sent_at`.
    Email, SMS and WhatsApp have no provider in Phase 1: the attempt is logged as failed
    with provider `unconfigured`, and the notification becomes `failed` with
    `No delivery provider is configured for this channel.` in `last_error`. No
    notification is marked sent without a successful attempt.
  - `GET /alerts/{id}/notifications` (permission `alerts.read`) returns the alert's
    notification records, oldest first, each with `delivery_logs`. Unknown and
    other-company alert IDs return 404.
  - Automatic evaluation now also covers `emergency` when a position reports an SOS alarm
    (`alarm: "sos"`) or an explicit `emergency`/`sos` flag; the alert is created on position
    ingestion with the fix as `position_id` and the ongoing trip when one exists.
  - Automatic evaluation now also covers `device_online` when a device that was offline
    (its stored status was `offline`) reports a new fix, or the position explicitly reports
    an online/restored state; the alert is created on position ingestion with the fix as
    `position_id` and the ongoing trip when one exists.
  - Automatic evaluation now also covers `geofence_entry` and `geofence_exit` when a
    vehicle enters or leaves an active geofence (see section 9). A rule with
    `geofence_ids` set only alerts for those geofences; an empty scope applies to all
    geofences.
  - Pending: device online status updates; notification templates, real email, SMS
    and WhatsApp providers, in-app read state and `vehicle_status` WebSocket messages.
- Permissions: `alerts.read` (every company role) allows listing and reading alerts and
  rules. `alerts.manage` (Company Admin, Fleet Manager) allows rule create/update/delete
  and alert acknowledge/resolve. A platform admin has neither permission and gets 403
  `forbidden`. Cross-company and unknown IDs return 404 `not_found`.
- Alert rule fields: `{id, name, description, alert_type, severity, vehicle_id,
  vehicle_registration_number, geofence_ids, geofence_names, inactive_geofence_ids,
  deleted_geofence_ids, threshold, cooldown_seconds, is_active, created_by, updated_by,
  created_at, updated_at}`. `alert_type` is one of `overspeed`, `offline`,
  `ignition_on`, `ignition_off`, `geofence_entry`, `geofence_exit`, `power_disconnect`,
  `device_online`, `emergency`, `unusual_stoppage`. `severity` is `low`, `medium`,
  `high` or `critical` (default `medium`). Invalid enum values or field shapes return 422.
- Rule scope: `vehicle_id: null` applies to all vehicles; a vehicle ID limits the rule to
  that vehicle. Unknown, other-company or archived vehicles return 404 (filtering lists
  by an archived vehicle ID is allowed and keeps its rules visible).
- Geofence scope: `geofence_ids` is an optional list of geofence IDs. It applies only to
  `geofence_entry` and `geofence_exit` rules; other rule types with a non-empty list
  return 400 `invalid_geofence_scope`. An empty list or `null` means all geofences.
  Unknown, other-company and deleted geofences return 404 `not_found`. Duplicate IDs are
  removed. The response returns `geofence_ids` and `geofence_names` (sorted by geofence
  name). `inactive_geofence_ids` lists the scoped geofences that are set inactive; they
  stay in the scope and make no alerts while inactive. Deleted geofences are omitted from
  `geofence_ids` and `geofence_names`, and are listed in `deleted_geofence_ids`. On PATCH,
  `geofence_ids` replaces the list, `null` or `[]` clears the scope, and changing the type away from geofence
  entry/exit while a scope is set returns 400 `invalid_geofence_scope`. The scope is saved
  in `alert_rule_geofences`. Deleting a geofence that a non-deleted rule still uses
  returns 409 `geofence_in_use`.
- Rule thresholds: `overspeed` needs `speed_kmh` (greater than 0, at most 300); `offline`
  needs `offline_minutes` (1 to 10080); `unusual_stoppage` needs `stoppage_minutes`
  (1 to 10080). Other rule types accept no threshold keys. Other values, extra keys or
  missing keys return 400 `invalid_threshold`. `cooldown_seconds` is 0 to 604800.
- Rule names are trimmed and unique per company among non-deleted rules, ignoring case
  and surrounding spaces; a duplicate returns 409 `name_exists`. Rules are listed newest
  first. `DELETE` is a soft delete: the rule is hidden, `is_active` becomes false and the
  name can be reused. A deleted rule cannot be read, updated or deleted again (404).
- Every rule create, update and delete, and every alert acknowledge and resolve, writes
  an `audit_logs` row (`alert_rule.create`, `alert_rule.update`, `alert_rule.delete`,
  `alert.acknowledge`, `alert.resolve`).
- `GET /alerts`: optional `status` (`open`, `acknowledged`, `resolved`), `type`
  (alert type), `vehicle_id`, and `from`/`to` on `occurred_at` (inclusive; `to` must be
  later than `from`). Invalid status returns 400 `invalid_status`; invalid type returns
  400 `invalid_alert_type`; a bad range returns 400 `invalid_time_range`; unknown or
  other-company `vehicle_id` returns 404. Newest `occurred_at` first. Pagination uses
  `page` (default 1) and `page_size` (default 25, max 100). Response is `{items, total,
  page, page_size}`.
- Alert item fields: `{id, vehicle_id, registration_number, device_id, trip_id, rule_id,
  alert_type, severity, status, occurred_at, position_id, message, details,
  acknowledged_by, acknowledged_at, resolved_by, resolved_at, created_at, updated_at}`.
  `registration_number` is `null` when the alert has no vehicle.
- Notification item fields: `{id, alert_id, channel, status, attempts, last_error,
  sent_at, created_at, updated_at, delivery_logs}`. `channel` is `in_app`, `email`, `sms`
  or `whatsapp`; `status` is `pending`, `sent` or `failed`; `attempts` counts dispatch
  tries. Delivery log fields: `{id, channel, provider, attempt, status,
  provider_message_id, error, attempted_at, created_at}`; `status` is `succeeded` or
  `failed`.
- `POST /alerts/{id}/acknowledge` works only on an `open` alert: it sets status
  `acknowledged`, `acknowledged_by` and `acknowledged_at`. `POST /alerts/{id}/resolve`
  works on an `open` or `acknowledged` alert: it sets status `resolved`, `resolved_by`
  and `resolved_at`, and keeps existing acknowledgement fields. Any other state returns
  409 `invalid_alert_state` with the current status in `details.status`.
- Pending: `driver_id` on alerts and reminders.

## 11. Reports

| Method | Path | Purpose |
|---|---|---|
| GET | `/reports/daily` | Daily movement report. |
| GET | `/reports/trips` | Trip history report. |
| GET | `/reports/distance` | Distance report. |
| GET | `/reports/idle` | Idle time report. |
| GET | `/reports/overspeed` | Overspeed report. |
| GET | `/reports/geofence` | Geofence events report. |
| GET | `/reports/driver-activity` | Driver activity report. |
| GET | `/reports/offline-vehicles` | Offline vehicles report. |
| GET | `/reports/device-health` | Device health report. |
| GET | `/reports/fleet-utilization` | Fleet utilization report. |
| POST | `/reports/export` | Create CSV/JSON export (`report_type`, `format`, filters). |
| GET | `/reports/exports` | List recent exports for the tenant (`limit`, default 20). Expired exports have no download link. |
| GET | `/reports/exports/{id}` | Export status and scoped download link. |
| GET | `/reports/exports/{id}/download` | Download the export file while it has not expired. |
| GET/POST/PATCH/DELETE | `/reports/schedules` | Scheduled reports. |

All report queries are tenant-scoped and date-bounded. Export files expire after one day.
Download checks tenant ownership and expiry. The report worker removes expired files and deletes export rows older than `REPORT_EXPORT_RETENTION_DAYS` (default 7).
Export `report_type` values: `daily`, `trips`, `distance`, `idle`, `overspeed`, `geofence`,
`offline-vehicles`, `device-health`, `fleet-utilization`. `format` is `csv` or `json`.
Filters are `start_date`, `end_date`, `vehicle_id` and `geofence_id` (geofence report only).

## 12. Subscription (SaaS)

| Method | Path | Purpose |
|---|---|---|
| GET | `/plans` | Active plans. |
| GET | `/subscription` | Current company subscription and usage. |
| POST | `/subscriptions` | Platform admin: create/change. |
| GET | `/invoices` | Company invoices. |
| POST | `/invoices/{id}/pay` | Start payment through the chosen provider (Phase 3). |

## 13. WebSocket `/ws/tracking`

Full URL: `ws://<api-host>/ws/tracking` (or `wss://` behind TLS). Implemented now:

1. Connect and send an auth message as the first message within 10 s:
   `{"type":"auth","token":"<access_token>","company_id":"<optional>"}`. Tokens in
   query strings are not used or accepted. `company_id`, when present, must match the
   company in the access token.
2. Server validates the JWT, user active state, company active state, membership and the
   `tracking.read` permission. On failure it closes with 4401 (unauthenticated or expired
   token) or 4403 (forbidden: no tracking permission, inactive membership or company,
   company mismatch).
3. Client subscribes: `{"type":"subscribe","vehicle_ids":["..."]}`. The server keeps only
   IDs that are active vehicles of the user's company (up to 500 IDs per message). Other
   IDs are ignored, never sent. Each subscribe message replaces the previous set. Invalid
   UUIDs and non-list values are ignored.
4. Server messages:
   - `{"type":"position","vehicle_id":"...","fix_time":"...","latitude":...,"longitude":...,"speed_kmh":...,"course":...,"ignition":...,"status":"moving"}`
     Sent once for each subscribed vehicle that has a stored current position right after
     subscribe, then again whenever its stored current position changes. `fix_time` is
     UTC; missing telemetry values are `null`.
   - `{"type":"alert","id":"...","vehicle_id":"...","device_id":"...","trip_id":...,"rule_id":...,"alert_type":"overspeed","severity":"high","status":"open","occurred_at":"...Z","position_id":...,"message":"...","details":{...},"created_at":"...Z"}`
     Sent once for each new alert of a subscribed active vehicle whose `created_at` is at
     or after the last subscribe message, in `created_at` order, up to 100 per poll.
     Alerts created before subscribe are not sent; they stay available through
     `/api/v1/alerts`. `trip_id`, `rule_id` and `position_id` are `null` when the alert
     has none. Raw Traccar attributes are never included.
   - `{"type":"pong"}` in reply to `{"type":"ping"}`.
   - `vehicle_status` messages are not sent yet.
   - Invalid JSON, unknown message types and repeated auth messages are ignored.
5. Heartbeat: WebSocket protocol ping/pong is handled by Uvicorn (default ping every 20 s,
   closes after 20 s without pong). Application `{"type":"ping"}` receives `{"type":"pong"}`.
6. Server closes sockets when the token expires (4401, checked at least every poll
   interval). Every 30 s by default it re-validates token, membership, company and
   permissions (4401/4403 when they no longer pass). Client messages over 32 KB close with
   1009; more than 30 client messages in one second close with 1008; unexpected server
   errors close with 1011.
7. Only mapped, tenant-filtered current position fields are sent. Raw Traccar events,
   Traccar IDs and protocol attributes are never forwarded.
8. Update delivery: the gateway polls `current_positions` and new `alerts` for the
   subscribed vehicles (default every 1 s) in a session with the tenant RLS context. This
   works while the Traccar consumer and the alert worker run in separate processes. Redis
   pub/sub fan-out is planned to replace polling when multiple API workers are used. If a
   device is unassigned, the stream stops sending for that vehicle; refresh
   `/tracking/current`.
9. Settings: `TRACKING_WS_AUTH_TIMEOUT_SECONDS=10`, `TRACKING_WS_POLL_SECONDS=1.0`,
   `TRACKING_WS_REVALIDATE_SECONDS=30`.

## 14. Traccar boundary

Never exposed to browsers: Traccar base URL, admin email/password, `/api/session` tokens,
Traccar device IDs not needed by the UI, raw protocol attributes. All Traccar calls happen
in `backend/app/integrations/traccar/`.
