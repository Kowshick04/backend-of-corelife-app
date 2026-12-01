from contextlib import asynccontextmanager
import time
from collections import defaultdict
import threading
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.api.router import api_router
from app.services.mqtt_service import mqtt_service
from app.services.db_service import db_service
from app.services.telemetry_cache import cache

# Thread-safe in-memory sliding-window rate limiter
class RateLimiter:
    def __init__(self, requests_per_minute: int = 300):
        self.rpm = requests_per_minute
        self.clients = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(self, client_ip: str) -> bool:
        now = time.time()
        with self._lock:
            # Purge requests older than 60 seconds
            history = [t for t in self.clients[client_ip] if now - t < 60.0]
            if len(history) >= self.rpm:
                self.clients[client_ip] = history
                return False
            history.append(now)
            self.clients[client_ip] = history
            return True

rate_limiter = RateLimiter(requests_per_minute=settings.RATE_LIMIT_RPM)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize PostgreSQL historian pool & background MQTT listener
    print("[BACKEND STARTUP] Initializing PostgreSQL SCADA historian...")
    db_service.start()
    if db_service.is_connected:
        cache.seed_from_snapshots(db_service.get_latest_snapshots())
    print("[BACKEND STARTUP] Initializing MQTT ingestion service...")
    mqtt_service.start()
    yield
    # Shutdown: Cleanly disconnect MQTT and drain DB writer
    print("[BACKEND SHUTDOWN] Terminating MQTT ingestion service...")
    mqtt_service.stop()
    print("[BACKEND SHUTDOWN] Closing PostgreSQL historian pool...")
    db_service.stop()

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Auraliss Industrial API Backend for Lokmangal Sugar & Jaggery Automation. "
                "Provides Keycloak OIDC authentication, granular point-level telemetry endpoints, "
                "and deterministic KPI calculation.",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url=f"{settings.API_V1_STR}/docs",
    redoc_url=f"{settings.API_V1_STR}/redoc",
    lifespan=lifespan
)

_TELEMETRY_READ_PREFIXES = (
    f"{settings.API_V1_STR}/scada",
    f"{settings.API_V1_STR}/points",
    f"{settings.API_V1_STR}/energy",
    f"{settings.API_V1_STR}/production",
    f"{settings.API_V1_STR}/maintenance",
    f"{settings.API_V1_STR}/zyren",
    f"{settings.API_V1_STR}/economics/live-margin",
)


def _extract_client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


# Security Headers & Rate Limiting Middleware
@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    # 1. Rate limiting by real Client IP (exempt /health, docs, and live GET telemetry)
    client_ip = _extract_client_ip(request)
    path = request.url.path
    is_exempt = (
        path.startswith(f"{settings.API_V1_STR}/docs")
        or path.startswith(f"{settings.API_V1_STR}/redoc")
        or path.startswith("/health")
        or (request.method == "GET" and path.startswith(_TELEMETRY_READ_PREFIXES))
    )
    if not is_exempt:
        if not rate_limiter.is_allowed(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "status": "error",
                    "detail": f"Rate limit exceeded. Maximum {rate_limiter.rpm} requests per minute allowed.",
                    "client_ip": client_ip
                },
                headers={"Retry-After": "60"}
            )

    # 2. Process request
    response: Response = await call_next(request)

    # 3. Inject Defensive HTTP Security Headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return response

# Hardened CORS: configurable for online frontend access, or restricted to localhost/LAN
_cors_regex = r".*" if settings.CORS_ALLOW_ALL else r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.0\.2\.2)(:\d+)?$"
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=_cors_regex,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Length", "X-Content-Type-Options"],
)

# Include API Router
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/health", tags=["System Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "mqtt_connected": mqtt_service.is_connected,
        "postgres_connected": db_service.is_connected,
        "db_rows_written": db_service.rows_written,
        "keycloak_realm": settings.KEYCLOAK_URL
    }

@app.get("/", tags=["Root"])
async def root():
    return {
        "message": f"Welcome to {settings.PROJECT_NAME}",
        "docs": f"{settings.API_V1_STR}/docs",
        "version": settings.VERSION
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.BACKEND_HOST, port=settings.BACKEND_PORT, reload=True)
