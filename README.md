# SAJO VTS — Vehicle & Bus Tracking Management System

\<p align="center">
&#x20; \<strong>Commercial Multi-Tenant GPS Fleet Tracking SaaS Platform\</strong>
\</p>

\<p align="center">
&#x20; Built for Indian fleet operators, transport companies, school buses, commercial vehicles and logistics businesses.
\</p>

\<p align="center">
&#x20; \<a href="[https://github.com/sathishkumar0513/Vehicle-Tracking-System](https://github.com/sathishkumar0513/Vehicle-Tracking-System)">GitHub Repository\</a> ·
&#x20; \<a href="[https://sathishkumar0513.github.io/Vehicle-Tracking-System/](https://sathishkumar0513.github.io/Vehicle-Tracking-System/)">Live Interactive Demo\</a>
\</p>

---

## 🚀 Live Interactive Demo

Explore the SAJO VTS interface through our standalone HTML demonstration.

[**Open SAJO VTS Interactive Demo →**](https://sathishkumar0513.github.io/Vehicle-Tracking-System/)

- Standalone HTML demonstration.
- Uses sample demonstration data.
- No backend installation required to view the demo.
- Demonstrates the proposed fleet-management interface.

> **Demo notice:** This is a demonstration interface using sample data. It does not represent live GPS tracking or a connection to physical tracking devices. Actual application functionality requires the SAJO VTS backend and configured GPS infrastructure.

---

## 📌 Project Overview

SAJO VTS is a commercial multi-tenant SaaS platform designed for GPS vehicle and bus tracking management.

Each registered company operates within its own isolated environment with independent:

- Users and role permissions
- Vehicles and vehicle categories
- GPS tracking devices
- Drivers and assignments
- Trips and trip history
- Live vehicle tracking
- Alerts and notifications
- Geofences
- Reports and analytics
- Company settings

**Data isolation is a core requirement.** One company must never be able to access another company's information.

| Project Information | Details                                                      |
| ------------------- | ------------------------------------------------------------ |
| Product             | SAJO VTS                                                     |
| Category            | GPS Fleet & Bus Tracking SaaS                                |
| Target Market       | India                                                        |
| Architecture        | Multi-tenant SaaS                                            |
| Current Phase       | Phase 1 – Authentication, tenancy, roles and RLS in progress |
| Backend             | Python 3.12, FastAPI                                         |
| Frontend            | React, Vite, TypeScript                                      |
| Database            | PostgreSQL 18                                                |
| GPS Integration     | Traccar 6.x                                                  |
| Production Target   | AWS EC2 + Docker + RDS PostgreSQL                            |

---

## ✨ Key Features

### Fleet Management

- Vehicle registration and management
- Vehicle categories
- Driver management
- Driver-to-vehicle assignments
- Vehicle status monitoring
- GPS device registration and management
- Device assignment history
- Device health monitoring

### Live GPS Tracking

- Live vehicle positions
- Interactive Leaflet maps
- GPS position history
- Route visualization
- Live tracking WebSocket
- Traccar server-side integration

### Trip Management

- Automatic trip detection
- Trip history
- Trip details
- Trip distance and duration summaries
- Route visualization
- Recorded trip events
- Vehicle and status filters

### Alerts & Notifications

- Overspeed alerts
- Ignition alerts
- Power-disconnect alerts
- Device-online alerts
- Offline vehicle alerts
- Unusual stoppage alerts
- Geofence entry and exit alerts
- Alert acknowledgement and resolution
- Notification records and delivery logs

### Geofence Management

- Circle geofences
- Polygon geofences
- Geofence event history
- Entry and exit detection
- Geofence-based alerts

### CCTV Monitoring

- Vehicle CCTV camera management
- RTSP camera relay using MediaMTX
- HLS video playback
- Secure, short-lived streaming links
- Backend-proxied camera streams
- Tenant and permission validation
- Camera password masking

### Reports & Analytics

- Daily reports
- Trip reports
- Distance reports
- Idle-time reports
- Overspeed reports
- Offline vehicle reports
- Device health reports
- Fleet utilization reports

### User & Company Management

- Multi-company architecture
- Company management
- User invitations
- Role-based access control
- Permission-based operations
- Company profile management
- Company-specific settings
- PostgreSQL Row-Level Security

---

## 🏗️ Technology Stack

| Layer                     | Technology                           |
| ------------------------- | ------------------------------------ |
| Backend                   | Python 3.12, FastAPI                 |
| ORM                       | SQLAlchemy 2                         |
| Database Migrations       | Alembic                              |
| Database                  | PostgreSQL 18                        |
| Geospatial Database       | PostGIS                              |
| Authentication            | Argon2id + JWT                       |
| Frontend                  | React + Vite                         |
| Programming Language      | TypeScript                           |
| Styling                   | Tailwind CSS                         |
| Maps                      | Leaflet                              |
| GPS Platform              | Traccar 6.x                          |
| CCTV Relay                | MediaMTX                             |
| Background Processing     | Redis + Celery (planned integration) |
| Containerization          | Docker                               |
| Reverse Proxy             | Nginx                                |
| Production Infrastructure | AWS                                  |

---

## 📁 Repository Structure

```text
Vehicle-Tracking-System/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── permissions/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── workers/
│   │
│   ├── migrations/
│   ├── tests/
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── features/
│   │   ├── hooks/
│   │   ├── services/
│   │   └── stores/
│   │
│   ├── package.json
│   └── pnpm-lock.yaml
│
├── deployment/
│   ├── docker/
│   ├── mediamtx/
│   ├── nginx/
│   └── scripts/
│
├── docs/
│   ├── index.html
│   ├── ARCHITECTURE.md
│   ├── DATABASE.md
│   ├── API.md
│   ├── GPS-INTEGRATION.md
│   ├── SECURITY.md
│   ├── DEPLOYMENT.md
│   ├── PILOT-TESTING.md
│   └── HARDWARE-QUESTIONNAIRE.md
│
├── scripts/
├── .env.example
├── .gitignore
├── README.md
└── start.bat
```

---

## ⚙️ Local Development Setup

### Prerequisites

Install the following:

- Python 3.12
- Node.js 22+
- PostgreSQL 18
- pnpm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/sathishkumar0513/Vehicle-Tracking-System.git

cd Vehicle-Tracking-System
```

### 2. Configure the Database

Create the database roles and databases using the setup script.

```bash
POSTGRES_ADMIN_PASSWORD='<postgres password>' python deployment/scripts/setup_local_db.py
```

### 3. Configure Environment Variables

Copy the environment template.

```bash
copy .env.example .env
```

Configure your local database credentials, JWT settings and other required environment variables.

Never commit `.env` or real credentials.

### 4. Backend Setup

```bash
cd backend

python -m venv .venv

.venv/Scripts/python -m pip install -r requirements.txt

.venv/Scripts/python -m alembic upgrade head

.venv/Scripts/python -m pytest

.venv/Scripts/python scripts/create_super_admin.py --email admin@sajo.in --full-name "SAJO Admin"

.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 5. Frontend Setup

Open another terminal.

```bash
cd frontend

pnpm install

pnpm dev
```

### 6. Access the Application

| Service           | Local URL                                                |
| ----------------- | -------------------------------------------------------- |
| Frontend          | [http://127.0.0.1:5173](http://127.0.0.1:5173)           |
| Backend API       | [http://127.0.0.1:8000](http://127.0.0.1:8000)           |
| API Documentation | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |

---

## 🔌 GPS & Traccar Integration

SAJO VTS uses Traccar as its GPS tracking integration layer.

Traccar integration is performed server-side. Browsers communicate with the SAJO VTS backend rather than directly with Traccar.

### Integration capabilities

- Device registration through IMEI
- Traccar device linking
- Device synchronization
- Position ingestion
- Current vehicle positions
- Historical position retrieval
- Live WebSocket updates
- Trip detection from position ingestion

### Device Synchronization

When `TRACCAR_ENABLED=true`, device registration creates or links a Traccar device using its IMEI.

Older local devices can be synchronized using:

```http
POST /api/v1/devices/{id}/sync
```

### Position Consumer

Start the Traccar WebSocket consumer:

```bash
.venv/Scripts/python -m app.workers.traccar_consumer
```

The consumer receives GPS positions and stores position history and current vehicle positions.

### Important Integration Note

Traccar integration, device synchronization and position ingestion have been tested using mocked tests. Live integration with a physical Traccar server and GPS hardware remains to be validated.

---

## 🗺️ Tracking & Trip Detection

Trip detection runs during position ingestion.

The system records:

- Trips
- Trip points
- Trip events

Trip information is available through:

```http
GET /api/v1/trips
GET /api/v1/trips/{id}
GET /api/v1/tracking/trips
```

Trip thresholds are currently fixed in code for Phase 1.

---

## 🔔 Alerts & Notifications

Alert rules and alerts are stored in the SAJO VTS database.

Supported alert categories include:

- Overspeed
- Ignition
- Power disconnect
- Geofence entry and exit
- Device online
- Vehicle offline
- Unusual stoppage

Position-based alert rules are evaluated during GPS position ingestion.

Offline and unusual-stoppage rules are evaluated by a periodic worker.

```bash
.venv/Scripts/python -m app.workers.alert_worker
```

Notification worker:

```bash
.venv/Scripts/python -m app.workers.notification_worker
```

In-app notification delivery is supported. Email, SMS and WhatsApp delivery require provider configuration.

---

## 📹 Vehicle CCTV Integration

SAJO VTS supports secure vehicle CCTV streaming through a MediaMTX relay.

### Architecture

RTSP cameras cannot be played directly by standard browser video players. SAJO VTS uses a server-side relay to provide browser-compatible streaming.

### Security Features

- RTSP camera URLs remain server-side.
- Camera passwords are masked in API responses.
- Short-lived signed streaming tokens.
- Tokens are restricted to a user, tenant and camera.
- Backend validates every playlist and segment request.
- Inactive or archived cameras lose their relay access.
- Relay HLS infrastructure remains private.

### Supported Playback

- HLS through hls.js or native browser support.
- HTTP streams through native video playback.
- WebRTC playback is currently unsupported.

MediaMTX configuration:

```text
deployment/mediamtx/mediamtx.yml
```

The relay requires appropriate local or production configuration before use.

---

## 🔐 Security Architecture

Security is a fundamental requirement of SAJO VTS.

The following rules are mandatory:

1. Never commit `.env` or real credentials.
2. Traccar credentials must remain on the server.
3. Every tenant-owned table must have `tenant_id` and PostgreSQL Row-Level Security.
4. Never derive the active tenant from a frontend-supplied tenant ID.
5. Use authenticated user membership to determine the active tenant.
6. Never modify Traccar database tables directly.
7. Use Traccar REST API and WebSocket integrations.
8. Never invent GPS data.
9. Store missing GPS values as `NULL` and preserve source timestamps.
10. Never report simulated GPS tests as physical hardware tests.

---

## 📡 API Overview

Main API groups include:

| Module             | Main Endpoints               |
| ------------------ | ---------------------------- |
| Authentication     | `/api/v1/auth/*`             |
| Companies          | `/api/v1/companies`          |
| Users              | `/api/v1/users`              |
| Roles              | `/api/v1/roles`              |
| Vehicles           | `/api/v1/vehicles`           |
| Vehicle Categories | `/api/v1/vehicle-categories` |
| GPS Devices        | `/api/v1/devices`            |
| Tracking           | `/api/v1/tracking/*`         |
| Trips              | `/api/v1/trips`              |
| Alerts             | `/api/v1/alerts`             |
| Alert Rules        | `/api/v1/alerts/rules`       |
| Geofences          | `/api/v1/geofences`          |
| Drivers            | `/api/v1/drivers`            |
| Reports            | `/api/v1/reports/*`          |
| CCTV               | `/api/v1/cctv/*`             |

Live tracking WebSocket:

```text
/ws/tracking
```

For complete API details, see [docs/API.md](docs/API.md).

---

## 📚 Project Documentation

| Document                                                 | Description                          |
| -------------------------------------------------------- | ------------------------------------ |
| [Architecture](docs/ARCHITECTURE.md)                     | System architecture                  |
| [Database Design](docs/DATABASE.md)                      | Database structure and relationships |
| [API Contract](docs/API.md)                              | API endpoints and contracts          |
| [GPS Integration](docs/GPS-INTEGRATION.md)               | Traccar and GPS integration          |
| [Security](docs/SECURITY.md)                             | Security architecture                |
| [Deployment](docs/DEPLOYMENT.md)                         | Deployment procedures                |
| [Pilot Testing](docs/PILOT-TESTING.md)                   | Pilot testing plan                   |
| [Hardware Questionnaire](docs/HARDWARE-QUESTIONNAIRE.md) | GPS hardware requirements            |

---

## ☁️ Production Deployment Target

The planned production architecture uses AWS infrastructure.

| Component          | Planned Technology    |
| ------------------ | --------------------- |
| Application Server | AWS EC2               |
| Database           | Amazon RDS PostgreSQL |
| Containers         | Docker Compose        |
| Reverse Proxy      | Nginx                 |
| Database Security  | PostgreSQL RLS        |
| GPS Integration    | Traccar               |
| Video Relay        | MediaMTX              |
| Monitoring         | AWS CloudWatch        |

Docker Compose configuration is prepared under:

```text
deployment/docker/
```

Production deployment, infrastructure hardening, monitoring and backup configuration must be validated before customer rollout.

---

## 📈 Development Roadmap

| Phase   | Scope                                                                                                                     | Status      |
| ------- | ------------------------------------------------------------------------------------------------------------------------- | ----------- |
| Phase 0 | Discovery, architecture and foundation                                                                                    | Complete    |
| Phase 1 | Authentication, tenancy, roles, RLS, vehicles, GPS devices, tracking, trips, alerts, drivers, reports, geofences and CCTV | In progress |
| Phase 2 | Full fleet features, trips, geofences, alerts and reports                                                                 | Planned     |
| Phase 3 | SaaS administration, subscription plans and billing                                                                       | Planned     |
| Phase 4 | Physical-device pilot, security audit and AWS deployment                                                                  | Planned     |
| Phase 5 | Mobile applications and advanced analytics                                                                                | Planned     |

### Phase 1 Implementation Progress

The current implementation includes:

- Authentication and company management foundations.
- Tenant isolation and role-based permissions.
- Vehicle and GPS device management.
- Driver management and vehicle assignments.
- Traccar device synchronization.
- GPS position ingestion and tracking APIs.
- Live tracking WebSocket and frontend map.
- Trip detection and trip management.
- Alert rules and alert lifecycle management.
- Notification records and delivery logs.
- Geofence creation and event detection.
- Fleet and device reports.
- Company settings.
- CCTV camera management and secure streaming relay.

Remaining integrations and production validation are tracked in the project documentation.

---

## 🧪 Testing & Validation

Run backend tests:

```bash
cd backend

.venv/Scripts/python -m pytest
```

Frontend checks should be run using the scripts defined in:

```text
frontend/package.json
```

Physical GPS hardware, live Traccar connectivity, CCTV infrastructure and production AWS deployment must be tested independently before commercial release.

---

## 🤝 Contributing

Contributions, feedback and suggestions are welcome.

For major changes:

1. Discuss the proposed feature.
2. Create a separate development branch.
3. Implement and test the changes.
4. Submit a pull request.

---

## 📄 License

License information will be added when the project's distribution and commercial licensing terms are finalized.

---

\<p align="center">   \<strong>SAJO VTS\</strong>\<br/>   Intelligent Vehicle & Bus Tracking Management\<br/>   Built by SAJO \</p>
