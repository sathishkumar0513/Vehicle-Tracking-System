# SAJO VTS — Deployment

Status: Phase 0. Nothing here has been deployed. AWS, DNS, billing and production changes
require explicit approval.

## 1. Local development environment (current)

| Component | State on this computer |
|---|---|
| PostgreSQL 18.6 | Installed and running on port 5432 |
| PostGIS | **Not installed** in local PostgreSQL |
| Docker Desktop | **Not installed** |
| Redis | **Not installed** |
| Traccar | **Not installed** |
| Java 21 | Installed (suitable for Traccar) |
| Node 22 / pnpm / Python 3.12 / Git / VS Code | Installed |

Local services (deferred by user):

- Option A (recommended): install Docker Desktop and run `deployment/docker/docker-compose.yml`
  for PostGIS PostgreSQL, Redis and Traccar.
- Option B: install PostGIS into PostgreSQL 18 via the EDB Stack Builder, then install Redis
  and Traccar natively on Windows.

## 2. Local compose services (prepared, not yet run)

`deployment/docker/docker-compose.yml`:

| Service | Image | Host port | Notes |
|---|---|---|---|
| `db` | `postgis/postgis:17-3.5` | 127.0.0.1:5433 | Local PostGIS database (optional once native PostGIS exists) |
| `redis` | `redis:7-alpine` | 127.0.0.1:6379 | Persistence enabled |
| `traccar` | `traccar/traccar:6.18.1` | 127.0.0.1:8082, 5023/tcp + 5000–5300 range | Own database `traccar_db`; admin UI restricted to localhost |

- Secrets come from the root `.env`; compose uses `${VAR:?message}` for required values.
- Traccar uses the same compose DB server with a separate `traccar_db` database (never
  touch SAJO tables from Traccar).
- These files are untested because Docker is not installed yet.

## 3. Production target (AWS, initial)

```
Route 53 (DNS + TLS via ACM/Let's Encrypt)
        |
        v
CloudFront + S3  (static React build)      S3 (exports, documents, backups)
        |
        v
EC2 (Ubuntu, Docker Compose)
  - Nginx (443, 80 -> 443; /api -> FastAPI; /ws -> FastAPI WS)
  - FastAPI (uvicorn workers)
  - Celery worker + beat
  - Redis (private)
  - Traccar 6.18.1 (API private; GPS ports public)
        |
        v
RDS PostgreSQL with PostGIS (private subnets)  or  self-managed PostgreSQL on EC2 for cost
CloudWatch (logs, metrics, alarms) + Secrets Manager
```

### Networking rules

- Public: 443 (and 80 redirect) only; GPS protocol TCP/UDP ports required by the devices
  (for GT06: TCP 5023, only after hardware confirmation).
- SSH (22 or restricted port) limited to admin IPs.
- PostgreSQL, Redis, Traccar API/UI: private only (security group references, no public IP).
- Security groups per tier; no 0.0.0.0/0 on database ports.
- UFW on the EC2 host mirrors the security group.

### Environment and secrets

- Secrets in AWS Secrets Manager: DB URLs/passwords for owner and app, JWT secret, Traccar
  admin credentials, provider API keys.
- Config in SSM Parameter Store or task env: `APP_ENV=production`, `CORS_ORIGINS`, etc.
- No real credentials in the repository, Docker images or CI logs.

## 4. Deployment steps (Phase 4, after approval)

1. Provision RDS PostgreSQL with PostGIS (or EC2 self-managed database), private subnets.
2. Create `sajo_vts_db` and roles with the production setup procedure (no default passwords).
3. Provision EC2, install Docker and Compose, configure UFW and security groups.
4. Deploy Traccar with its own `traccar_db`; change the default admin password; restrict 8082.
5. Deploy Redis (private), FastAPI, Celery worker/beat, Nginx.
6. Run Alembic migrations with `sajo_vts_owner`; start services with `sajo_vts_app`.
7. Build the frontend and publish to S3 + CloudFront; configure `/api` and `/ws` origin routing.
8. Configure DNS in Route 53 and TLS certificates.
9. Configure CloudWatch logs, alarms (CPU, disk, 5xx rate, Traccar disconnected, Celery queue
   depth, backup failures).
10. Run health checks and the pilot test plan.

## 5. Health checks

| Check | Endpoint / method |
|---|---|
| API liveness | `GET /health` |
| API versioned health | `GET /api/v1/health` |
| API readiness (Phase 1) | DB `SELECT 1`, Redis `PING`, Traccar `GET /api/server` |
| Traccar | Internal `/api/server` from backend; container health |
| PostgreSQL | `pg_isready` inside the container / RDS monitoring |
| Redis | `redis-cli ping` |
| Celery | Worker ping; queue depth alarm |
| Frontend | CloudFront health / synthetic check |

## 6. Backup and restore (procedure to be tested in Phase 4)

- RDS: automated daily snapshots + point-in-time recovery; retention >= 7 days (confirm budget).
- Self-managed PostgreSQL: nightly `pg_dump -Fc` of `sajo_vts_db` and `traccar_db`, encrypted,
  copied to S3 with lifecycle rules; weekly base backup if WAL archiving is used.
- Redis is cache/queue only; no critical backup requirement, but AOF is enabled.
- Exports/reports stored in S3 with versioning and restricted access.
- Restore procedure:
  1. Provision a fresh PostgreSQL instance with PostGIS.
  2. Restore the latest dump (and WAL if applicable).
  3. Point the backend at the restored instance with the same roles.
  4. Run `alembic current`, verify schema version, and run smoke checks.
  5. Verify tenant isolation and record counts for a sample of companies.
  6. Document date, dump used, duration and verifier in the pilot log.
- Restore drills are required before the pilot is declared ready.

## 7. Rollback and safety

- Deployments use versioned images. Roll back by redeploying the previous image tag.
- Database migrations must be backward compatible for one release where possible.
- No deployment happens without explicit user approval.
- No production data edits without explicit authorization.
