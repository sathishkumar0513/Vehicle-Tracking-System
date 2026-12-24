# SAJO VTS — Pilot Testing Plan

Scope: initial pilot with 3–5 physical vehicles (buses and cars), 2+ companies to prove tenant
isolation, for a 30-day operational period. No result is marked "passed" without evidence
(screenshot, log excerpt, database query, or device confirmation).

## 1. Entry criteria

- [ ] Phase 1–3 features complete and automated tests pass.
- [ ] Physical devices identified with completed [HARDWARE-QUESTIONNAIRE.md](HARDWARE-QUESTIONNAIRE.md).
- [ ] Traccar deployed with private API access and GPS ports reachable by device SIMs.
- [ ] HTTPS domain live, secrets in Secrets Manager, no default passwords anywhere.
- [ ] Backup and restore drill completed on staging.
- [ ] Cross-tenant access test suite passes.

## 2. Test matrix

### 2.1 Device connectivity (physical)

| ID | Test | Evidence | Status |
|---|---|---|---|
| HW-01 | GT06 device connects to Traccar on the confirmed port | Traccar log + device shows online | Pending |
| HW-02 | SAJO registers device by IMEI and maps it to one vehicle | SAJO DB + UI | Pending |
| HW-03 | SIM/APN survives device reboot and network loss | Device reconnects and positions resume | Pending |
| HW-04 | AIS-140 device keeps government backend reporting and SOS intact after any config | Vendor confirmation + test record | Pending (needs device) |
| HW-05 | Device power disconnect is reported | Alert + delivery log | Pending |
| HW-06 | Multiple devices online at once (3–5 vehicles) | Live dashboard | Pending |
| HW-07 | Device shows vehicle registration and correct category | UI | Pending |

### 2.2 Live tracking and history (physical)

| ID | Test | Evidence | Status |
|---|---|---|---|
| LT-01 | Vehicle moves, marker updates with correct position within expected delay | Live map capture | Pending |
| LT-02 | Speed, ignition, course and last update match device data | Compare with Traccar | Pending |
| LT-03 | Moving/stopped/offline states change correctly | UI + DB | Pending |
| LT-04 | Follow vehicle and search/filter work | UI | Pending |
| LT-05 | Historical route renders without straight-line jumps across gaps | Route + trip points | Pending |
| LT-06 | Two companies see only their own vehicles on map and WebSocket | Cross-company live test | Pending |

### 2.3 Trips, alerts and reports (physical + simulated)

| ID | Test | Evidence | Status |
|---|---|---|---|
| TA-01 | Trip detected for a real bus route with realistic distance/duration | Trip record vs known route | Pending |
| TA-02 | Stoppage time at stops is measured | Trip detail | Pending |
| TA-03 | GPS gap splits trip or marks gap event | Trip events | Pending |
| TA-04 | Overspeed alert fires at threshold and respects cooldown | Alert + notification | Pending |
| TA-05 | Offline alert fires after threshold and recovery is recorded | Alert + device online event | Pending |
| TA-06 | Geofence entry/exit alerts fire with no false startup alerts | Geofence event log | Pending |
| TA-07 | Emergency button event shown separately and not blocked by rules | Alert record + device/vendor check | Pending |
| TA-08 | Notification delivery status reflects provider confirmation | Delivery log | Pending |
| TA-09 | Daily, distance, trip, idle, overspeed, geofence, driver, offline, device health and utilization reports show correct data | Report outputs | Pending |
| TA-10 | PDF and Excel exports respect company and date filters | Files + checks | Pending |

### 2.4 Multi-tenant, security and operations

| ID | Test | Evidence | Status |
|---|---|---|---|
| SA-01 | Company A cannot read/update/delete Company B data via API or UI | Automated tests + manual attempt | Pending |
| SA-02 | WebSocket subscription to another company's vehicle delivers nothing | Automated test | Pending |
| SA-03 | Roles enforce permissions server-side (try forbidden actions) | API test results | Pending |
| SA-04 | Login lockout and rate limits work | Test log | Pending |
| SA-05 | Tokens expire, refresh rotates and reuse is detected | Test log | Pending |
| SA-06 | Audit logs record sensitive actions | Audit table query | Pending |
| SA-07 | Traccar credentials absent from frontend build and API responses | Grep/build review | Pending |
| SA-08 | Backup taken and restore drill completed with data verified | Restore log | Pending |
| SA-09 | CloudWatch alarms received for a staged failure | Alarm history | Pending |
| SA-10 | No critical/high findings remain from security review | Audit report | Pending |

## 3. Simulated vs physical

- Automated development tests use a mocked Traccar and synthetic positions. Passing them
  never counts as a hardware result.
- Every HW-xx test requires the physical device, active SIM and confirmed connection. Record
  device IMEI (masked in reports), firmware, date/time and tester.
- AIS-140 tests require separate validation with the manufacturer and government backend
  constraints respected.

## 4. 30-day pilot log

| Week | Focus | Result |
|---|---|---|
| 1 | Device installation, live tracking, tenant isolation | — |
| 2 | Trips, alerts, geofences, notifications | — |
| 3 | Reports, exports, backup/restore drill | — |
| 4 | Stability, offline behaviour, performance review, sign-off | — |

## 5. Exit criteria

- All critical tests passed with evidence.
- No open critical security vulnerability.
- Backup restore proven.
- Known limitations documented and accepted by the product owner.
- Sign-off recorded with date and approver.
