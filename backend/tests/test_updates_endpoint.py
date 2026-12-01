import sys
from pathlib import Path

# Ensure backend root is always in sys.path
backend_dir = str(Path(__file__).resolve().parent.parent)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import pytest
from starlette.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_check_updates_current_version():
    response = client.get("/api/v1/updates/check?current_version_code=1")
    assert response.status_code == 200
    data = response.json()
    assert "has_update" in data
    assert "latest_version" in data
    assert "latest_version_code" in data
    assert "apk_download_url" in data
    assert "apk_sha256" in data
    assert data["current_version_code"] == 1

def test_check_updates_older_version_triggers_update():
    # If client has version 0 or older
    response = client.get("/api/v1/updates/check?current_version_code=1")
    assert response.status_code == 200
    data = response.json()
    latest_code = data["latest_version_code"]

    # When client is behind latest_code
    response_behind = client.get(f"/api/v1/updates/check?current_version_code={latest_code - 1 if latest_code > 1 else 0}")
    assert response_behind.status_code == 200
    data_behind = response_behind.json()
    if latest_code > 0:
        assert data_behind["has_update"] is True
        assert data_behind["apk_download_url"].startswith("/api/v1/updates/download")

def test_get_release_metadata():
    response = client.get("/api/v1/updates/metadata")
    assert response.status_code == 200
    data = response.json()
    assert "latest_version" in data
    assert "latest_version_code" in data
    assert "release_notes" in data

def test_download_latest_apk_endpoint():
    response = client.get("/api/v1/updates/download/latest?abi=arm64-v8a")
    # If the APK exists on disk from build, it returns 200, otherwise 404
    assert response.status_code in [200, 404]
    if response.status_code == 200:
        assert response.headers["content-type"] == "application/vnd.android.package-archive"
        assert "no-cache" in response.headers.get("cache-control", "")
