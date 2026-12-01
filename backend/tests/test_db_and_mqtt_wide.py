import sys
from pathlib import Path

backend_dir = str(Path(__file__).resolve().parent.parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import datetime
import json
from fastapi.testclient import TestClient
from app.main import app
from app.services.db_service import (
    unwrap_scada_value,
    normalize_tag_name,
    build_wide_row,
    build_tall_rows,
    serialize_scada_row,
    TABLE_NUMERIC_COLS,
    TABLE_BOOL_COLS,
)
from app.services.telemetry_cache import TelemetryCache


def test_unwrap_scada_value():
    assert unwrap_scada_value([32.15]) == 32.15
    assert unwrap_scada_value([False]) is False
    assert unwrap_scada_value(False) is False
    assert unwrap_scada_value(None) is None
    assert unwrap_scada_value([]) is None


def test_normalize_tag_name():
    assert normalize_tag_name("AUTO/MANUAL") == "auto_manual"
    assert normalize_tag_name("PMM_AUTO/MANUAL") == "pmm_auto_manual"
    assert normalize_tag_name("NO.OF.CYCLE") == "no_of_cycle"
    assert normalize_tag_name("DROP_TIME(F1)") == "drop_time_f1"
    assert normalize_tag_name("PRDS01") == "prds01"


def test_build_wide_row_brownsugar_with_nulls():
    payload = {
        "d": {
            "PRDS01": None,
            "PRDS02": [2.45],
            "FC_RUN_FB": [False],
            "OP_RUN_FB": [True],
            "NEW_CUSTOM_TAG": [99.5],
        },
        "ts": "2026-11-30T16:47:38.863926",
    }
    res = build_wide_row("brownsugar", payload)
    assert res is not None
    table_name, row = res
    assert table_name == "scada_brownsugar"
    assert row["plc_ts"] == "2026-11-30T16:47:38.863926"
    assert row["prds01"] is None
    assert row["prds02"] == 2.45
    assert row["fc_run_fb"] is False
    assert row["op_run_fb"] is True
    assert json.loads(row["extra_tags"]) == {"NEW_CUSTOM_TAG": 99.5}


def test_build_wide_row_pyttank_bare_scalar_and_settings_special_keys():
    pyt_payload = {
        "d": {
            "SYRUP_BRIX": [65.0],
            "START_BATCH": False,
            "ALARM": [False],
        },
        "ts": "2026-11-30T16:19:59.064870",
    }
    tbl, row = build_wide_row("PytTank", pyt_payload)
    assert tbl == "scada_pyttank"
    assert row["syrup_brix"] == 65.0
    assert row["start_batch"] is False
    assert row["alarm"] is False

    settings_payload = {
        "d": {
            "NO.OF.CYCLE": [11],
            "DROP_TIME(F1)": [30],
            "PMM_AUTO/MANUAL": [True],
        },
        "ts": "2026-11-30T16:20:00",
    }
    tbl_s, row_s = build_wide_row("Settings", settings_payload)
    assert tbl_s == "scada_settings"
    assert row_s["no_of_cycle"] == 11.0
    assert row_s["drop_time_f1"] == 30.0
    assert row_s["pmm_auto_manual"] is True


def test_total_wide_column_count_is_82():
    total = sum(len(v) for v in TABLE_NUMERIC_COLS.values()) + sum(len(v) for v in TABLE_BOOL_COLS.values())
    assert total == 82


def test_telemetry_cache_topic_update():
    c = TelemetryCache()
    c.update_from_topic_payload("brownsugar", {
        "d": {"PRDS01": [3.51], "OP_RUN_FB": [True], "FC_TT": None},
        "ts": "2026-11-30T11:35:00",
    })
    assert c.assets["PRDS01"]["value"] == 3.51
    assert c.assets["PT_PRDS_HDR_01"]["value"] == 3.51
    assert c.assets["OP_RUN_FB"]["status"] == "ACTIVE"
    assert c.assets["FC_TT"]["quality"] == "OFFLINE"


def test_build_tall_rows_skips_nulls_and_handles_types():
    rows = build_tall_rows("PytTank", {
        "d": {
            "SYRUP_BRIX": [65.0],
            "START_BATCH": False,
            "ALARM": [True],
            "RPM": None,
        },
        "ts": "2026-11-30T16:19:59",
    })
    assert ("PytTank", "SYRUP_BRIX", 65.0, None) in rows
    assert ("PytTank", "START_BATCH", 0.0, False) in rows
    assert ("PytTank", "ALARM", 1.0, True) in rows
    assert len(rows) == 3


def test_serialize_scada_row_and_scada_latest_endpoint():
    dt = datetime.datetime(2026, 11, 30, 12, 0, 0, tzinfo=datetime.timezone.utc)
    serialized = serialize_scada_row({"id": 1, "received_at": dt, "prds01": 3.5})
    assert serialized["received_at"] == "2026-11-30T12:00:00+00:00"
    assert serialized["prds01"] == 3.5

    client = TestClient(app)
    resp = client.get("/api/v1/scada/latest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    for key in ("brownsugar", "PMM", "PytTank", "Settings"):
        assert key in body


def test_auth_enabled_toggle_allows_dev_access():
    from app.core.config import settings

    original = settings.AUTH_ENABLED
    client = TestClient(app)
    try:
        settings.AUTH_ENABLED = False
        resp = client.get("/api/v1/zyren/pulse")
        assert resp.status_code == 200

        settings.AUTH_ENABLED = True
        resp_denied = client.get("/api/v1/zyren/pulse")
        assert resp_denied.status_code == 401
    finally:
        settings.AUTH_ENABLED = original


def test_tag_endpoints_never_500_and_lt_cst_returns_200():
    from app.core.config import settings
    from app.services.telemetry_cache import cache

    original = settings.AUTH_ENABLED
    client = TestClient(app)
    try:
        settings.AUTH_ENABLED = False
        # Even before PLC data arrives, none of these should return 500
        for path in (
            "/api/v1/energy/motors/MTR_PBP_01/electrical",
            "/api/v1/energy/motors/MTR_OP_AGT/electrical",
            "/api/v1/maintenance/interlocks/MTR_OP_AGT",
            "/api/v1/maintenance/vfd-slip/MTR_OP_AGT",
            "/api/v1/maintenance/standbys/MTR_PBP_02",
            "/api/v1/production/tanks/LC_PBT",
            "/api/v1/production/tanks/LT_CST",
            "/api/v1/production/silos/LC_BIN_01",
            "/api/v1/production/silos/LC_BIN_02",
        ):
            r = client.get(path)
            assert r.status_code == 200, f"{path} returned {r.status_code}: {r.text}"

        # Seed from realistic DB snapshots and verify live mapped values
        cache.seed_from_snapshots({
            "brownsugar": {"prds01": 3.34, "prds02": 3.35, "op_run_fb": True, "op_trip_fb": False, "pyt_loadcell": 1250.0, "plc_ts": "2026-11-30T17:50:00"},
            "PytTank": {"net_weight": 950.0, "batch_weight": 2000.0},
            "PMM": {"vacuum": -500.0, "start": True},
            "Settings": {"pmm_run_fb": True, "pmm_trip_fb": False},
        })
        r_hdr = client.get("/api/v1/energy/steam-header/PT_PRDS_HDR_01")
        assert r_hdr.status_code == 200
        assert r_hdr.json()["pressure_kg_per_cm2"] == 3.34

        r_tank = client.get("/api/v1/production/tanks/LT_CST")
        assert r_tank.status_code == 200
        assert r_tank.json()["net_weight_t"] == 0.95
    finally:
        settings.AUTH_ENABLED = original
