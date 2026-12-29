# SAJO VTS — GPS Integration

## 1. Responsibility split

- **Traccar** talks to GPS trackers, decodes protocols, identifies devices by IMEI/unique ID,
  stores its own positions and events in its own database.
- **SAJO** consumes Traccar through REST and one persistent server-side WebSocket. SAJO maps
  Traccar devices to SAJO devices and tenants, stores validated positions in `sajo_vts_db`,
  fan-outs live data to authorized users, and runs trips, alerts, geofences and reports.
- SAJO never modifies Traccar tables and never exposes Traccar to browsers.

## 2. Traccar deployment baseline

| Item | Requirement |
|---|---|
| Version | Traccar 6.18.1 (current at Phase 0; pin the version in compose) |
| Runtime | Java 21+ (Java 21.0.12 installed locally) |
| Memory | 2 GB host minimum; JVM heap tuned (`-Xmx`) |
| Database | Dedicated database `traccar_db`, separate from `sajo_vts_db` |
| API / UI port | 8082, private (Docker network or localhost only) |
| GPS protocol ports | Only required TCP/UDP ports open; GT06 family default TCP 5023; range 5000–5300 per Traccar defaults |
| WebSocket | `ws://<internal-host>:8082/api/socket` (not public) |
| Admin account | Non-default password, stored only in server env/secrets |
| Time | Host and JVM in UTC; SAJO stores UTC |

Deployment steps (Docker, once Docker Desktop is installed):

1. Start PostGIS/PostgreSQL, Redis and Traccar from `deployment/docker/docker-compose.yml`.
2. Create the Traccar admin user and change the default password.
3. Create a dedicated API user or use the admin only from the backend.
4. Confirm `GET /api/server` works from the backend network.
5. Do not open 8082 in the host firewall for customer traffic.

## 3. Integration module

Location: `backend/app/integrations/traccar/` (implemented in Phase 1; tested with mocked HTTP and WebSocket only).

| File | Responsibility |
|---|---|
| `traccar_client.py` | HTTP client: base URL, auth/session token refresh, timeouts, retry with exponential backoff, error mapping. Never logs credentials. |
| `traccar_devices.py` | Create/update device in Traccar, lookup by IMEI/uniqueId, device status. |
| `traccar_positions.py` | Fetch latest and historical positions for a device and time range. |
| `traccar_events.py` | Consume Traccar events (ignition, alarm, geofence, device online/offline) and normalize them. |
| `traccar_websocket.py` | Persistent server-side WebSocket client: connect, authenticate, subscribe to devices, heartbeat, reconnect with backoff, backfill after reconnect. |
| `traccar_reports.py` | Pull trip and summary reports when needed (for reconciliation only, not as the primary trip store). |
| `traccar_mappers.py` | Pure functions mapping Traccar devices/positions/events to SAJO models and units (knots -> km/h, etc.). Unit-tested. |

Integration rules:

- All Traccar access is server-side. No Traccar URL, token or credential leaves the backend.
- Every Traccar device ID maps to exactly one SAJO `gps_devices.traccar_device_id` in one
  tenant. Unknown devices are logged as `security_events` / integration warnings and ignored.
- Device registration flow: validate IMEI (15 digits) -> create in Traccar -> save in SAJO
  atomically; if the SAJO transaction fails, mark the Traccar device for cleanup.
- Retries: exponential backoff with jitter, capped (for example 1 s -> 2 s -> 4 s ... max 60 s),
  max attempts for request calls; infinite reconnect loop for the WebSocket with health metric.
- Auth errors (401/403) refresh the Traccar session token, then retry once; repeated failure
  raises an integration alert.

### Implemented now (mock-tested)

- `traccar_client.py`: session login via `POST /api/session` (cookie reused), timeout,
  bounded retries with exponential backoff (default 3 retries, 0.5 s base), one re-login
  after 401/403, `409` mapped to a conflict error. Logs and errors never include
  credentials.
- `traccar_devices.py`: create by IMEI (`uniqueId`), list, find by IMEI, and
  `ensure_device` which reuses an existing Traccar device when create reports a duplicate
  (409 or 400 mentioning "unique"). `POST /devices` calls this before saving locally when
  `TRACCAR_ENABLED=true`; `POST /devices/{id}/sync` links older local devices.
- `traccar_mappers.py`: pure functions for devices and positions (knots to km/h, strict
  booleans, NULL for missing or untrusted telemetry, coordinate/range/future-time checks).
- `traccar_websocket.py` + `app/workers/traccar_consumer.py`: one server-side WebSocket
  consumer using the Traccar session cookie. Position messages go to the ingestion
  service; event messages are ignored until event processing is added. Reconnects use
  exponential backoff (base 1 s, max 60 s by default). Run from `backend/`:
  `.venv/Scripts/python -m app.workers.traccar_consumer` (needs `TRACCAR_ENABLED=true` and
  Traccar credentials).
- `traccar_positions.py` / `traccar_reports.py`: position and trip-report queries for later
  reconciliation use.
- Ingestion (`app/services/ingestion_service.py`): resolves the device by Traccar device ID,
  then by IMEI through two `SECURITY DEFINER` SQL functions (migration 0003); switches the
  session to the mapped tenant RLS context; stores the position (`ON CONFLICT DO NOTHING`);
  updates `gps_devices.last_communication_at`; upserts `current_positions` only when the
  fix is newer. Unknown devices are written to `security_events`
  (`traccar_unknown_device`) and ignored. Inactive or faulty devices are rejected.
- Movement status rule: `moving` when motion is true or reported speed > 3 km/h; `stopped`
  when a speed is reported at or below 3 km/h, or motion/ignition is false; otherwise
  `unknown`. Ingestion stores `external_power` and tracks `stopped_since` (the start of
  the current stop run) on `current_positions`. `offline` is set only by the offline
  alert worker.
- Trip detection (`app/services/trip_service.py`) runs inside the ingestion transaction
  for newer fixes of an assigned device and stores the result in `trips`, `trip_points`
  and `trip_events`. See section 8 for the implemented rules.
- Attribute mapping: `ignition`, `motion` and `power` (external power) only when Traccar
  sends a real boolean; `batteryVoltage` only when a non-negative number. `attributes` JSON
  keeps only bounded scalar values (max 64 keys, strings cut to 200 characters; nested
  objects and lists are dropped). Missing values stay NULL.
- Unknown-device security events are written once per received position; throttling of
  repeated unknown devices is pending.
- Alert evaluation (`app/services/alert_evaluation.py`): `overspeed`, `ignition_on`,
  `ignition_off`, `power_disconnect`, `emergency` and `device_online` rules run inside
  the ingestion transaction for newer fixes of an assigned device (savepoint isolates
  alert failures). Ignition and power alerts compare the new fix with the previous
  stored state; the first fix never alerts. `geofence_entry` and `geofence_exit` alerts
  run inside the ingestion transaction for newer fixes of an assigned device: the fix
  is checked against each active geofence in Python (great-circle distance for circles,
  ray casting for polygons) and compared with the last known state per vehicle and
  geofence in `geofence_states`. A state change creates an alert for each active rule of
  the matching type, with the rule cooldown. A first fix inside a geofence creates an
  entry alert. `offline` and `unusual_stoppage` rules run in `app/workers/alert_worker.py`
  (run with `.venv/Scripts/python -m app.workers.alert_worker`; default scan every 60 s)
  in one tenant-RLS transaction per active company. Offline uses
  `gps_devices.last_communication_at`; stoppage uses `current_positions.stopped_since`.
  Every new alert creates notification records; `app/workers/notification_worker.py`
  writes delivery logs for pending records. See section 10 and [API.md](API.md) section 10.

Still pending: reconnect backfill, device health snapshots, event processing, REST event
report, real notification providers,
Redis live fan-out (the browser WebSocket gateway currently polls the database),
partition maintenance worker.
None of this has been run against a real Traccar server (Traccar is not installed
locally).

## 4. Position ingestion rules

Incoming Traccar position -> `TraccarPositionMapper` -> validation -> storage.

Validation:

| Rule | Action |
|---|---|
| Latitude in [-90, 90] and longitude in [-180, 180], both present | Else reject and log |
| `fix_time` present and not in the future beyond a small clock skew (e.g. 5 min) | Else reject and log |
| Device known and active (not archived, status `active`) | Unknown: log `traccar_unknown_device` and ignore. Inactive/faulty: reject |
| Traccar position `id` present (positive integer) | Else reject and log |
| `speed` normalised from knots to km/h; negative or non-numeric speed stored as NULL | Never fabricate |
| `course` 0–359.99; outside range stored as NULL | Never fabricate |
| `ignition`/`motion`/`battery`/`external_power` | Store only when Traccar reports them, else NULL |
| `accuracy` | Store when reported |

Idempotency and ordering:

- Unique key per partition: `(tenant_id, device_id, traccar_position_id, fix_time)`;
  replayed positions are ignored (`ON CONFLICT DO NOTHING`).
- Out-of-order fixes within retention are stored in history, but `current_positions` is
  updated only when `fix_time` is newer than the stored `fix_time`.
- A position older than the current one triggers no live alert by default.
- Stale positions: if a device's last valid fix is older than an active offline rule
  threshold, the offline alert worker creates an offline alert (once per offline episode,
  with cooldown) and sets `current_positions.status = 'offline'`. The next ingested fix
  restores the derived movement status.
- Reconnect backfill: after a WebSocket reconnect or outage, fetch positions from Traccar
  since the last stored `received_at`/`fix_time` for active devices, then resume live.

## 5. GT06 devices

Before enabling a GT06-family tracker, confirm:

- Manufacturer, exact model and firmware version.
- Whether the device truly uses the GT06 protocol (many vendors ship variants).
- Supported tracker port in Traccar for that model (default 5023, some models differ).
- IMEI printed on the device matches the tracker.
- SIM data plan, operator, APN, and SMS command set for server IP/port configuration.
- Device is configured to report to the SAJO Traccar server. Configuration is done through
  the manufacturer-supported method only (usually SMS commands or vendor platform).
- Document the original server settings so the device can be restored.

Do not guess SMS commands. Confirm them in the device manual or with the vendor.

## 6. AIS-140 devices

AIS-140 (VLTD) devices in India have regulatory requirements. Traccar support alone does
**not** make a device or SAJO AIS-140 compliant.

Before any change:

1. Verify the device model's AIS-140 type approval.
2. Confirm manufacturer support for reporting to a third-party server while keeping
   government backend connectivity.
3. Record existing government backend configuration (IPs, ports, protocol) and emergency
   button behavior.
4. Obtain the manufacturer's authorized configuration procedure.
5. Confirm the change keeps mandated emergency communication and government reporting intact.
6. Test on a bench or a single non-critical device, never on a live passenger service first.

Emergency messages (SOS) must remain separate from ordinary customer notifications and must
not be delayed, suppressed or modified by customer alert rules. All AIS-140 configuration
details are documented per device model in the hardware questionnaire. If any requirement
cannot be confirmed, stop and do not modify the device.

## 7. Live distribution

Current Phase 1 flow (no Redis yet):

```
Traccar WS (consumer worker) -> validate -> positions + current_positions
    -> browser WS gateway polls current_positions for subscribed tenant vehicles
    -> only sockets authorized for that vehicle
```

Planned scaled flow: the consumer publishes a tenant-safe payload to Redis pub/sub and the
FastAPI WebSocket gateway forwards it instead of polling `current_positions`.

- One persistent upstream Traccar WebSocket per deployment (consumer), not per user.
- Live payloads contain only fields the UI needs: vehicle_id, fix_time, lat, lon, speed km/h,
  course, ignition, status. Raw attributes stay in the database.
- The gateway polls every 1 s by default (`TRACKING_WS_POLL_SECONDS`), so live latency is
  about that interval; a new fix appears after the consumer commits it. If the consumer is
  down, no new position messages arrive and the REST endpoints still serve the last stored
  positions. No fake positions are produced.
- New alerts for subscribed vehicles are sent as `alert` messages over `/ws/tracking`;
  `vehicle_status` messages are still pending.

## 8. Trip detection (implemented, fixed thresholds)

Trip detection runs in `app/services/trip_service.py`, inside the position ingestion
transaction, for each newer fix of an assigned device. State between fixes is stored in
`trips.detection_meta`, so no extra process, Redis or Celery worker is needed in Phase 1.
Thresholds are fixed in code for now (per-company settings are pending):

| Rule | Implemented value |
|---|---|
| Trip start | Ignition ON, or speed above 3 km/h, or reported motion |
| Trip end | Ignition OFF (`ignition_off`), or stationary for 5 min (`stopped`) |
| Stationary | Speed at or below 1 km/h, or motion false, for 300 s |
| GPS gap | Fix gap above 300 s, or implied speed above 200 km/h |
| Minimum trip distance | 0.2 km; shorter trips get status `invalid` |
| Unassign | Closes the ongoing trip with reason `device_unassigned` |

Rules:
- Start and end apply only to fixes that update `current_positions` (newer than the last
  accepted fix). Fixes for an unassigned device create no trip. Only one trip per vehicle
  can be `ongoing` (partial unique index).
- A stationary timer starts on the first stationary fix and is cleared by any non-stationary
  fix. The trip closes when the timer reaches 300 s.
- On a GPS gap (time gap above 300 s or implied straight-line speed above 200 km/h), the
  trip closes at the previous fix with reason `gps_gap` and end time = previous fix time.
  A `gps_gap` event records `gap_seconds`, `implied_speed_kmh` and `previous_fix_time`.
  No distance is added across the gap. The next qualifying fix starts a new trip.
- Trip points keep valid fixes in sequence order. Distance is the sum of great-circle
  segments between consecutive fixes. An interval counts as moving when the previous fix
  speed was above 3 km/h; all other intervals are stoppage. Average speed = distance /
  moving time. Max speed = highest reported fix speed.
- Each trip has `start` and `end` events (end `details` includes `reason`).

Pending: `driver_id`, start/end addresses, `stop`/`overspeed`/`ignition_on`/
`ignition_off` events, per-company thresholds, and a scheduled/on-demand trip builder.
Traccar trip reports are still for reconciliation only, not the primary trip store.

## 9. Geofence processing

- Geofences do not use PostGIS. Circles store `center_latitude`, `center_longitude` and
  `radius_m`; polygons store a JSONB array of `[latitude, longitude]` pairs.
- Shape validation runs in the API schema. Inside checks run in Python during position
  ingestion (`app/services/geofence_service.py`): great-circle distance (haversine) for
  circles and ray casting for polygons.
- The last known inside/outside state per vehicle and geofence is stored in
  `geofence_states`. A first fix inside a geofence creates an entry alert.
- Geofences apply to all vehicles when `vehicle_id` is null, or to one vehicle when set.
  Inactive and deleted geofences are skipped.
- Entry and exit alerts are normal `alerts` rows with `alert_type` `geofence_entry` or
  `geofence_exit`, and `details` holding `geofence_id` and `geofence_name`. They follow
  the same rule and cooldown logic as other alerts and are listed by
  `GET /api/v1/geofences/events`.

## 10. Alert evaluation summary

| Alert | Trigger source |
|---|---|
| Overspeed | Position speed above rule threshold, with cooldown per vehicle |
| Vehicle offline | No valid fix for the offline threshold |
| Ignition ON/OFF | Ignition state transition from positions/events |
| Geofence entry/exit | Python inside check shows a vehicle entered or left an active geofence |
| Power disconnection | External power false / power-cut event from device |
| Device connection restored | Device back online after an offline episode |
| Emergency button | Device SOS event (kept separate from customer rules) |
| Unusual stoppage | Stoppage longer than threshold at an unexpected location/time |

Alert thresholds are per-company rules. Notifications record provider confirmation before
showing `delivered`.

Implemented now: per-company rules (`alert_rules`) and alerts (`alerts`) with tenant RLS,
rule CRUD, alert list/detail/acknowledge/resolve and `/alerts/{id}/notifications`
through `/api/v1/alerts`. Automatic evaluation runs for `overspeed`, `ignition_on`,
`ignition_off`, `power_disconnect`, `emergency`, `device_online`, `geofence_entry` and
`geofence_exit` during position ingestion, and for `offline` and `unusual_stoppage` in the periodic
`app.workers.alert_worker` (default 60 s). Cooldown is
per rule and vehicle. Offline alerts use `gps_devices.last_communication_at`; stoppage
alerts use `current_positions.stopped_since`; devices without an active vehicle
assignment are skipped. Offline evaluation also marks `current_positions.status =
'offline'`; a new fix clears it. New alerts for subscribed vehicles are sent as `alert`
messages on `/ws/tracking`. Each new alert creates pending notification records;
`app.workers.notification_worker` writes delivery logs (`in_app` succeeds, email/SMS/
WhatsApp fail until a provider is configured). Real notification providers are still
pending (see [API.md](API.md) section 10).

## 11. Testing with simulated GPS data

- Automated tests use a fake Traccar server (mocked HTTP and WebSocket) and synthetic
  positions. Covered cases: valid fix, invalid coordinates, duplicate, out-of-order, stale,
  unknown device, offline, reconnected, ignition transitions, overspeed, multiple devices
  at once.
- Tests assert that missing telemetry stays NULL and that no cross-tenant position leaks.
- Simulated tests **do not** prove physical device connectivity. A physical GT06/AIS-140
  test requires the actual device, SIM and confirmation over the network, and is recorded
  in [PILOT-TESTING.md](PILOT-TESTING.md).
