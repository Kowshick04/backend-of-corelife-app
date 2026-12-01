# Lokmangal Backend Architecture & Implementation Documentation

## 1. System Architecture & Live URLs

```
[ Plant PLCs ] ──(MQTT: brownsugar, PytTank, PMM, Settings)──▶ [ broker.emqx.io:1883 ]
                                                                        │
                                                                        ▼
[ Frontend / Mobile ] ◀──(HTTPS / SSE: lokmangal.auraliss.in)── [ FastAPI Backend (:8011) ]
         │                                                              │
         ▼                                                              ▼
[ Keycloak (:8280) ]                                      [ PostgreSQL (:5432 / lokmangal_scada) ]
  https://auth.auraliss.in                                 - public.scada_brownsugar (22 tags)
  Realm: lokmangal-realm                                   - public.scada_pmm        (14 tags)
  User:  lokmangal01                                       - public.scada_pyttank    (22 tags)
                                                           - public.scada_settings   (24 tags)
                                                           - scada_raw.telemetry_raw_tall
```

### Live Endpoints
| Purpose | Public Hosted URL | Local LAN URL |
| :--- | :--- | :--- |
| **Live Stream (SSE)** | `https://lokmangal.auraliss.in/api/v1/scada/stream` | `http://192.168.68.69:8011/api/v1/scada/stream` |
| **Latest Snapshot (`GET`)** | `https://lokmangal.auraliss.in/api/v1/scada/latest` | `http://192.168.68.69:8011/api/v1/scada/latest` |
| **Base API URL** | `https://lokmangal.auraliss.in/api/v1` | `http://192.168.68.69:8011/api/v1` |
| **Health Check** | `https://lokmangal.auraliss.in/health` | `http://192.168.68.69:8011/health` |
| **Keycloak Auth** | `https://auth.auraliss.in/realms/lokmangal-realm` | `http://192.168.68.69:8280/realms/lokmangal-realm` |

---

## 2. PostgreSQL Database (`192.168.68.75:5432/lokmangal_scada`)

* **Credentials**: User `auraliss_admin` / Database `lokmangal_scada`
* **Wide Tables (`public` schema — 82 typed columns total)**:
  * `public.scada_brownsugar` (22 tags)
  * `public.scada_pmm` (14 tags)
  * `public.scada_pyttank` (22 tags)
  * `public.scada_settings` (24 tags)
  * Every wide table includes `id`, `received_at TIMESTAMPTZ`, `plc_ts TEXT`, and `extra_tags JSONB` (captures any new PLC tags automatically), indexed on `(received_at DESC)`.
* **Tall Table (`scada_raw` schema)**:
  * `scada_raw.telemetry_raw_tall` (`id`, `time`, `topic`, `tag`, `val_raw`, `val_bool`, `raw_packet_id`), indexed on `(tag, time DESC)` and `(topic, time DESC)`.
* **Atomic Dual-Write (`app/services/db_service.py`)**:
  * Uses `psycopg_pool.ConnectionPool` + a non-blocking `queue.Queue(maxsize=2000)` background writer (`pg-scada-writer`).
  * Each MQTT packet is written in a single transaction to both `public.scada_<topic>` (`INSERT ... RETURNING *`) and `scada_raw.telemetry_raw_tall` (`executemany`, skipping `null` tags).

---

## 3. Live MQTT Ingestion & SCADA Mapping

* **Topics (`app/services/mqtt_service.py`)**: Subscribes to `brownsugar`, `PytTank`, `PMM`, `Settings` (QoS `0`, Clean Session `True`) on `broker.emqx.io:1883`.
* **Payload Handling**: Unwraps both `[val]` arrays and bare scalars (e.g., `"START_BATCH": false`), preserves `null`s, and normalizes special PLC keys (`AUTO/MANUAL` -> `auto_manual`, `NO.OF.CYCLE` -> `no_of_cycle`, `DROP_TIME(F1)` -> `drop_time_f1`).
* **SCADA Asset Mapping (`app/services/telemetry_cache.py`)**:
  * Seeds from PostgreSQL on startup (`seed_from_snapshots()`).
  * Maps live PLC tags into SCADA tag IDs (`PT_PRDS_HDR_01`, `PT_PRDS_HDR_02`, `MTR_PBP_01`, `MTR_PBP_02`, `MTR_OP_AGT`, `MTR_FCS`, `MTR_PMM_GBM`, `LC_PBT`, `LT_CST`, `LC_BIN_01`, `LC_BIN_02`, `TT_SYR_CLF`, `TT_VC_01`, `VT_VC_01`).
  * `None` guards in `energy.py`, `maintenance.py`, and `production.py` prevent `500` errors; `LT_CST` accepts `"Level Transmitter"` in `/api/v1/production/tanks/{tag_id}`.

---

## 4. Single Live Stream (`/api/v1/scada/stream`)

* Implemented in `app/api/v1/scada.py` with `Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no` for reverse proxies.
* On connect, immediately emits `event: scada_snapshot` from PostgreSQL.
* On every MQTT commit, `db_service` broadcasts `event: scada_update` in memory to all connected `asyncio.Queue` subscribers.
* Sends a `keepalive` comment every 15 seconds when idle.

---

## 5. Security, Rate Limiting & Keycloak

* **Proxy-Aware Rate Limiting (`app/main.py`)**:
  * Extracts real client IP from `X-Forwarded-For` -> `X-Real-IP` -> `request.client.host`.
  * Exempts `/health`, `/docs`, `/redoc`, and `GET` telemetry reads (`/scada/*`, `/points/*`, `/energy/*`, `/production/*`, `/maintenance/*`, `/zyren/*`, `/economics/live-margin`).
  * Caps other routes at `RATE_LIMIT_RPM=3000` per real client IP.
* **Keycloak (`docker/docker-compose.yml`, `docker/keycloak-realm/lokmangal-realm.json`)**:
  * Running on port `8280` (`https://auth.auraliss.in`), realm `lokmangal-realm`, client `lokmangal-mobile-app`.
  * User: `lokmangal01` / `Lokmangal@2026` (roles: `role_c_suite`, `role_plant_head`, `role_executive_viewer`).
* **Production Hardening Checklist**:
  1. Set `AUTH_ENABLED=true` and `SCADA_REQUIRE_AUTH=true`.
  2. Set `CORS_ALLOW_ALL=false` (or restrict to your frontend domain).
  3. Move secrets to `.env` and rotate default passwords.
  4. Move MQTT from public `broker.emqx.io` to a private authenticated TLS broker.
  5. Run `uvicorn` under `systemd` or Docker (`restart: unless-stopped`) and add retention for `scada_raw.telemetry_raw_tall`.
