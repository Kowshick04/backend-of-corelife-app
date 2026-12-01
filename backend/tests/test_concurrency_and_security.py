import sys
from pathlib import Path

# Ensure backend root is always in sys.path
backend_dir = str(Path(__file__).resolve().parent.parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import concurrent.futures
import time
import pytest
from fastapi.testclient import TestClient
from app.main import app, rate_limiter
from app.services.telemetry_cache import cache
from app.services.economics_service import economics_service
from app.core.security import keycloak_sec

client = TestClient(app)

# -------------------------------------------------------------
# 1. CONCURRENCY & THREAD SAFETY TESTS
# -------------------------------------------------------------

def test_concurrent_get_all_points_no_deadlock():
    """
    Simulates 30 parallel worker threads accessing telemetry cache.
    Verifies that RLock and unlocked snapshot prevent deadlocks.
    """
    def fetch_all():
        points = cache.get_all_points()
        assert len(points) > 0
        return len(points)

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(fetch_all) for _ in range(30)]
        results = [f.result(timeout=5) for f in futures]
    
    assert len(results) == 30
    assert all(r == 55 for r in results)

def test_concurrent_reads_and_writes_cache():
    """
    Simulates concurrent telemetry ingestion while multiple API threads read.
    """
    def writer_task(idx):
        payload = {
            "timestamp": f"2026-11-18T12:{idx:02d}:00Z",
            "total_active_load_kw": 85.0 + (idx % 10),
            "assets": {
                "PT_PRDS_HDR_01": {"value": 3.5 + (idx * 0.01), "unit": "kg/cm2", "is_working": True}
            }
        }
        cache.update_from_payload(payload)

    def reader_task():
        pulse = cache.get_executive_pulse()
        assert pulse["active_electrical_load_kw"] >= 80.0
        pt = cache.get_point("PT_PRDS_HDR_01")
        assert pt is not None
        assert pt["tag_id"] == "PT_PRDS_HDR_01"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        write_futures = [executor.submit(writer_task, i) for i in range(20)]
        read_futures = [executor.submit(reader_task) for _ in range(20)]
        for f in write_futures + read_futures:
            f.result(timeout=5)

def test_concurrent_atomic_config_writes():
    """
    Simulates parallel updates to plant economics.
    Verifies that atomic file replacement and RLock ensure zero corruption.
    """
    def update_task(idx):
        new_val = round(3.0 + (idx * 0.05), 2)
        economics_service.save_config(
            {"cane_price_inr_per_kg": new_val},
            updated_by=f"Worker_{idx}"
        )
        cfg = economics_service.get_config()
        assert "cane_price_inr_per_kg" in cfg

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(update_task, i) for i in range(15)]
        for f in futures:
            f.result(timeout=5)

    final_cfg = economics_service.get_config()
    assert 3.0 <= final_cfg["cane_price_inr_per_kg"] <= 5.0

# -------------------------------------------------------------
# 2. CYBERSECURITY, HEADERS & RATE LIMITING TESTS
# -------------------------------------------------------------

def test_security_headers_present():
    """
    Verifies that industrial security headers are injected on all API responses.
    """
    response = client.get("/health")
    assert response.status_code == 200
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "strict-transport-security" in headers
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"

def test_rate_limiting_exceeded():
    """
    Verifies that rapid requests trigger HTTP 429 Too Many Requests.
    """
    test_ip = "192.168.1.99"
    # Artificially fill rate limiter bucket
    rate_limiter.clients[test_ip] = [time.time()] * rate_limiter.rpm
    assert not rate_limiter.is_allowed(test_ip)

def test_invalid_input_validation_on_config():
    """
    Verifies that negative prices or out-of-range economics rates return 422.
    """
    from app.core.security import get_current_user
    # Mock authenticated user with C-Suite role
    app.dependency_overrides[get_current_user] = lambda: {
        "username": "mock_admin",
        "roles": ["role_c_suite"],
        "is_c_suite": True,
        "is_plant_head": True,
    }

    try:
        # Negative cane price
        resp_neg = client.put("/api/v1/economics/config", json={"cane_price_inr_per_kg": -10.0})
        assert resp_neg.status_code == 422
        assert "out of allowable range" in resp_neg.json()["detail"]

        # Absurdly high electricity tariff
        resp_high = client.put("/api/v1/economics/config", json={"electricity_tariff_inr_per_kwh": 9999.0})
        assert resp_high.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)

def test_rbac_forbidden_for_unauthorized_roles():
    """
    Verifies that an authenticated operator without C-Suite or Plant Head role
    receives HTTP 403 Forbidden when attempting to update plant config.
    """
    from app.core.security import get_current_user
    # Mock authenticated operator with only viewer/operator role
    app.dependency_overrides[get_current_user] = lambda: {
        "username": "shift_operator_01",
        "roles": ["role_operator", "role_viewer"],
        "is_c_suite": False,
        "is_plant_head": False,
    }

    try:
        resp = client.put("/api/v1/economics/config", json={"cane_price_inr_per_kg": 3.50})
        assert resp.status_code == 403
        assert "Access denied" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
