import sys
from pathlib import Path

# Ensure backend root is always in sys.path
backend_dir = str(Path(__file__).resolve().parent.parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import pytest
import requests
from fastapi.testclient import TestClient
from app.main import app
from app.services.telemetry_cache import cache

client = TestClient(app)

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"

def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    assert "version" in response.json()

def test_unauthenticated_request_fails():
    response = client.get("/api/v1/points/PT_PRDS_HDR_01")
    assert response.status_code == 401
    assert "Authorization header missing" in response.json()["detail"]

def test_authenticated_granular_point_request():
    from app.core.security import get_current_user

    # 1. Fetch real Keycloak token if reachable, or use dependency override for CI/isolated runners
    headers = {}
    try:
        token_resp = requests.post(
            "http://127.0.0.1:8280/realms/lokmangal-realm/protocol/openid-connect/token",
            data={
                "client_id": "lokmangal-mobile-app",
                "username": "lokmangal01",
                "password": "Lokmangal@2026",
                "grant_type": "password"
            },
            timeout=2
        )
        if token_resp.status_code == 200:
            access_token = token_resp.json()["access_token"]
            headers = {"Authorization": f"Bearer {access_token}"}
        else:
            raise RuntimeError("Keycloak returned non-200")
    except Exception:
        # Fallback for CI / environments without Keycloak container
        app.dependency_overrides[get_current_user] = lambda: {
            "sub": "mock-ceo-uuid",
            "username": "lokmangal_ceo",
            "email": "ceo@lokmangal.com",
            "roles": ["role_c_suite", "role_plant_head", "admin"],
            "is_c_suite": True,
            "is_plant_head": True,
            "plant_id": "lokmangal_01",
        }
        headers = {"Authorization": "Bearer mock_ci_token"}

    try:
        # 2. Query individual point: PT_PRDS_HDR_01
        resp_pt = client.get("/api/v1/points/PT_PRDS_HDR_01", headers=headers)
        assert resp_pt.status_code == 200
        pt_data = resp_pt.json()
        assert pt_data["tag_id"] == "PT_PRDS_HDR_01"
        assert pt_data["area"] == "Header (PRDS)"
        assert pt_data["category"] == "Pressure Transmitter"
        assert pt_data["domain"] == "ENERGY"
        
        # 3. Query individual point using MORPHED alias: AUR_PRS_P_ZN01_01
        resp_morphed = client.get("/api/v1/points/AUR_PRS_P_ZN01_01", headers=headers)
        assert resp_morphed.status_code == 200
        assert resp_morphed.json()["tag_id"] == "PT_PRDS_HDR_01"
        
        # 4. Query Energy Total Load
        resp_energy = client.get("/api/v1/energy/total-load", headers=headers)
        assert resp_energy.status_code == 200
        assert "value_kw" in resp_energy.json()
        
        # 5. Query Production Summary
        resp_prod = client.get("/api/v1/production/summary", headers=headers)
        assert resp_prod.status_code == 200
        assert "cumulative_production_today_t" in resp_prod.json()
        
        # 6. Query Zyren Shift Operations Briefing
        resp_zyren = client.get("/api/v1/zyren/briefing", headers=headers)
        assert resp_zyren.status_code == 200
        assert resp_zyren.json()["briefing"]["speaker"] == "Zyren"

        # 7. Query Production Plan Calendar
        resp_cal = client.get("/api/v1/production/plan/calendar?year=2026&month=11", headers=headers)
        assert resp_cal.status_code == 200
        cal_data = resp_cal.json()
        assert cal_data["year"] == 2026
        assert cal_data["month"] == 11
        assert cal_data["month_name"] == "NOVEMBER 2026"
        assert len(cal_data["days"]) == 30
        assert cal_data["days"][0]["day"] == 1
        assert "shifts" in cal_data["days"][0]
        assert len(cal_data["days"][0]["shifts"]) == 3

        # 8. Query Energy Demand History Graph (ISO 50001)
        resp_hist = client.get("/api/v1/energy/history?range=shift", headers=headers)
        assert resp_hist.status_code == 200
        hist_data = resp_hist.json()
        assert hist_data["time_range"] == "shift"
        assert hist_data["contract_limit_kw"] == 140.0
        assert "summary" in hist_data
        assert hist_data["summary"]["peak_kw"] > 0
        assert len(hist_data["data_points"]) > 20
        assert "total_kw" in hist_data["data_points"][0]
        assert "vfd_kw" in hist_data["data_points"][0]

        # 9. Query Economics Config (INR/kg)
        resp_econ_cfg = client.get("/api/v1/economics/config", headers=headers)
        assert resp_econ_cfg.status_code == 200
        econ_cfg = resp_econ_cfg.json()["config"]
        assert "cane_price_inr_per_kg" in econ_cfg
        assert "product_sale_price_inr_per_kg" in econ_cfg

        # 10. Query Live Margin (Per-Kg economics)
        resp_margin = client.get("/api/v1/economics/live-margin", headers=headers)
        assert resp_margin.status_code == 200
        margin_rep = resp_margin.json()["report"]
        assert margin_rep["net_margin_per_kg"] > 0
        assert "total_cost_per_kg" in margin_rep
        assert "shift_net_profit_inr" in margin_rep

        # 11. Run What-If Simulation
        resp_sim = client.post(
            "/api/v1/economics/simulate",
            headers=headers,
            json={"cane_price_inr_per_kg": 3.40, "product_sale_price_inr_per_kg": 52.00}
        )
        assert resp_sim.status_code == 200
        sim_data = resp_sim.json()["simulation"]
        assert "simulated" in sim_data
        assert "profit_delta_per_kg" in sim_data
    finally:
        app.dependency_overrides.pop(get_current_user, None)

if __name__ == "__main__":
    pytest.main(["-v", __file__])
