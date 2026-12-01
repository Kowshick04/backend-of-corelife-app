# Lokmangal Industrial API Backend

FastAPI backend for the **Lokmangal Agro Industrial Operations Platform** (Sugar & Jaggery Automation), providing real-time 4-topic MQTT ingestion, PostgreSQL wide + tall historian storage, SSE live streaming, and Keycloak RBAC.

---

## Quick Start

### 1. Setup Virtual Environment
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. Run the Server
```bash
# Development (auth bypassed for local/frontend testing)
AUTH_ENABLED=false .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8011 --proxy-headers --forwarded-allow-ips="*"

# Production (Keycloak JWT enforced)
AUTH_ENABLED=true SCADA_REQUIRE_AUTH=true .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8011 --proxy-headers --forwarded-allow-ips="*"
```

### 3. Run Tests
```bash
.venv/bin/pytest -v
```

---

## Environment Variables (`app/core/config.py`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `BACKEND_HOST` | `0.0.0.0` | Server bind host |
| `BACKEND_PORT` | `8011` | Server bind port |
| `AUTH_ENABLED` | `true` | Enforce Keycloak JWT on protected routes |
| `SCADA_REQUIRE_AUTH` | `false` | Enforce Keycloak JWT on `/api/v1/scada/*` |
| `CORS_ALLOW_ALL` | `true` | Allow external frontend origins (`false` restricts to localhost/LAN) |
| `RATE_LIMIT_RPM` | `3000` | Per-IP requests/min limit (real IP via `X-Forwarded-For` / `X-Real-IP`) |
| `KEYCLOAK_URL` | `http://127.0.0.1:8280/realms/lokmangal-realm` | Keycloak realm URL |
| `KEYCLOAK_JWKS_URL` | `http://127.0.0.1:8280/realms/lokmangal-realm/protocol/openid-connect/certs` | Keycloak JWKS public keys |
| `MQTT_BROKER` | `broker.emqx.io` | MQTT broker host |
| `MQTT_PORT` | `1883` | MQTT broker port |
| `POSTGRES_HOST` | `192.168.68.75` | PostgreSQL host |
| `POSTGRES_PORT` | `5432` | PostgreSQL port |
| `POSTGRES_DB` | `lokmangal_scada` | PostgreSQL database name |
| `POSTGRES_USER` | `auraliss_admin` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `ArcangelPostgres2026!` | PostgreSQL password |

---

## Key Endpoints

* **Health**: `GET /health`
* **Live SCADA Stream (SSE)**: `GET /api/v1/scada/stream`
* **Latest SCADA Snapshot**: `GET /api/v1/scada/latest`
* **Telemetry Points**: `GET /api/v1/points`, `GET /api/v1/points/{tag_id}`, `GET /api/v1/points/stream/live`
* **Energy (ISO 50001)**: `GET /api/v1/energy/total-load`, `/steam-header/{tag_id}`, `/motors/{tag_id}/electrical`, `/sec`, `/history`
* **Production (ISA-95)**: `GET /api/v1/production/summary`, `/silos/{tag_id}`, `/tanks/{tag_id}`, `/process-variables/{tag_id}`, `/valves/{tag_id}`, `/plan/calendar`
* **Maintenance (TPM/RCM)**: `GET /api/v1/maintenance/anomalies`, `/interlocks/{tag_id}`, `/vfd-slip/{tag_id}`, `/standbys/{tag_id}`
* **Zyren AI**: `GET /api/v1/zyren/pulse`, `/briefing`
* **Economics**: `GET /api/v1/economics/config`, `PUT /api/v1/economics/config`, `GET /api/v1/economics/live-margin`, `POST /api/v1/economics/simulate`
* **OTA Updates**: `GET /api/v1/updates/check`, `/download/latest`, `/metadata`, `PUT /api/v1/updates/metadata`
