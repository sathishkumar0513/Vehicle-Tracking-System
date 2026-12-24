# SAJO VTS — Security

Status: Phase 0 baseline. Controls marked "Phase 1" are implemented and tested in Phase 1.

## 1. Authentication

- Password hashing: Argon2id (`argon2-cffi`), tuned memory/time cost; rehash on login when
  parameters change. No plaintext or reversible storage.
- Password policy: minimum 10 characters, reject common passwords; no forced periodic
  rotation without breach evidence.
- Access token: JWT, short-lived (default 15 min), signed with a strong secret from
  env/Secrets Manager, containing user ID, membership/tenant ID, role and permission
  version (not a full permission list to keep tokens small; permissions are checked server-side).
- Refresh token: opaque random value, stored **hashed** in `refresh_tokens`, rotated on every
  refresh. Reuse of an already-rotated token revokes the token family and logs a
  `security_events` row.
- Logout revokes the refresh token family.
- Account lockout after `LOGIN_MAX_FAILED_ATTEMPTS` failures for `LOGIN_LOCKOUT_MINUTES`
  (stored in `users`, works across processes). Per-IP login/refresh rate limiting uses an
  in-process sliding window for now; replace it with Redis when Redis is installed. Every
  attempt goes to `login_history`; security-relevant events to `security_events`.
- Refresh token reuse revokes the whole token family and records a high-severity
  `refresh_token_reuse` security event.
- Implemented in Phase 1 and covered by tests in `backend/tests/test_auth.py`.
- JWT signing secret must be >= 32 random bytes. Startup fails in production if the secret
  or Traccar credentials are missing or still set to `change-me`.

## 2. Authorization

- RBAC with granular permissions (`permissions`, `role_permissions`), checked by FastAPI
  dependencies on every route. Frontend checks are only for user experience.
- Required roles: SAJO Super Admin, Company Admin, Fleet Manager, Dispatcher, Viewer.
- Tenant is taken from the authenticated user's membership. A company ID from the client is
  verified against memberships; it is never trusted on its own.
- Vehicle-level restrictions via `user_vehicle_permissions` (view/manage) are enforced in
  list queries, detail endpoints, WebSocket subscriptions, reports and exports.
- All queries go through tenant-aware repositories that require a tenant context object.
- Platform admin access to tenant data happens only through dedicated, audited service
  functions, never by disabling RLS for normal requests.

## 3. Database security

- Runtime connects as `sajo_vts_app` (NOSUPERUSER, NOBYPASSRLS). Migrations use
  `sajo_vts_owner`. `postgres` is never used by the app.
- RLS enabled and forced on every tenant table. Tenant context is set per transaction with
  `set_config('app.tenant_id', ..., true)`. Connections reset context when returned to the pool.
- Composite `(tenant_id, id)` foreign keys prevent cross-tenant references.
- Parameterized SQL only (SQLAlchemy / bound parameters). No string-built SQL.
- Automated cross-tenant tests are mandatory for every tenant table and endpoint group.

## 4. Network and exposure

- Production: HTTPS only. HTTP redirects to HTTPS. HSTS enabled.
- PostgreSQL and Redis are private (no public endpoint, security group restricted to app hosts).
- Traccar web/API port (8082) is private to the backend network. Only required GPS tracker
  ports open publicly.
- SSH restricted to known admin IPs, key-based login, password login disabled.
- CORS: explicit origin allowlist per environment; credentials allowed only for those origins.
- Security headers via Nginx: HSTS, `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy`, and a Content-Security-Policy tuned for the app and map tiles.
- Frontend never receives Traccar credentials, Traccar URLs or internal IDs.

## 5. WebSocket security

Implemented for `/ws/tracking`:
- Authentication required within 10 seconds via the first message (token not in query string).
- Token, user active state, membership, company status and `tracking.read` are checked on
  auth and re-checked every 30 s; sockets close on token expiry, membership removal, company
  suspension or permission change (close codes 4401/4403).
- Subscriptions are intersected with active vehicles of the user's company; the server
  filters every outgoing message by subscribed vehicle IDs. No cross-tenant broadcast.
- Client messages over 32 KB close with 1009; more than 30 client messages per second close
  with 1008.
- Pending: per-IP connection limits and Redis-backed shared rate limits.

## 6. Input and file security

- Pydantic schemas validate all request bodies and query parameters; unknown fields rejected.
- Coordinates, timestamps, IMEI, registration numbers, phone and email normalized and validated.
- File uploads (vehicle documents, logos, report templates): allowlist of MIME types and
  extensions, size cap, generated storage keys, never executed, served via signed links or
  through an authenticated endpoint; tenant prefix enforced on storage keys.
- Report exports and downloads verify tenant ownership and use short-lived signed links.

## 7. Secrets and configuration

- Local: `.env` (git-ignored, generated by `deployment/scripts/setup_local_db.py`).
  `.env.example` has placeholders only.
- Production: AWS Secrets Manager / SSM, injected at deploy time; no secrets in images or
  repository. CloudWatch logs must be scrubbed of tokens, passwords, Authorization headers
  and GPS raw payloads beyond what is needed.
- Traccar admin credentials: server-side only, unique per environment, rotated on suspicion.
- Database passwords for `sajo_vts_owner` and `sajo_vts_app` are different, random, rotated
  per environment.
- Never log passwords, JWTs, refresh tokens, API keys or full device SIM numbers.

## 8. Auditability

- `audit_logs`: login/logout? (login goes to `login_history`), company changes, user/role
  changes, vehicle/device/driver changes, geofence changes, alert rule changes, exports,
  subscription changes, platform admin access.
- Append-only semantics for audit, login and security tables.
- Every request carries a request ID for correlation.

## 9. Provider notifications

- In-app, email, SMS and WhatsApp delivery go through providers. A message is marked
  `delivered` only after provider confirmation. Without confirmation, statuses remain
  `sent`/`unknown`/`failed` with the provider error.
- Provider credentials stay server-side. Recipient numbers are masked in logs.

## 10. Verification checklist (Phase 1 exit)

- [ ] Password hashing and login lockout tests.
- [ ] Access token expiry, refresh rotation and reuse detection tests.
- [ ] Permission tests for every role and route.
- [ ] Cross-tenant access tests for API, repositories, RLS, reports, exports and WebSocket.
- [ ] Traccar credentials never present in frontend build output or API responses.
- [ ] CORS rejects unknown origins.
- [ ] File upload validation tests.
- [ ] Logs contain no secrets (manual review + automated grep test).
- [ ] Dependency scan and secret scan in CI (Phase 4 audit).
