import os
import json
import hashlib
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.security import require_roles

router = APIRouter(prefix="/updates", tags=["In-App Updates & Releases"])

METADATA_PATH = os.path.join(settings.DATA_DIR, "release_metadata.json")
RELEASES_DIR = os.path.join(settings.DATA_DIR, "releases")
FRONTEND_APK_DIR = os.path.join(settings.ROOT_DIR, "frontend", "build", "app", "outputs", "flutter-apk")

class UpdateCheckResponse(BaseModel):
    has_update: bool
    latest_version: str
    latest_version_code: int
    current_version_code: int
    mandatory_update: bool
    release_notes: str
    apk_download_url: str
    apk_sha256: str
    release_date: str

class UpdateMetadataModel(BaseModel):
    latest_version: str
    latest_version_code: int
    minimum_supported_version: str
    minimum_supported_code: int
    release_notes: str
    apk_filename: str
    apk_sha256: Optional[str] = "auto_computed"
    release_date: str
    mandatory_update: bool = False

def _compute_sha256(filepath: str) -> str:
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def _resolve_release_apk_path(filename: str = "app-arm64-v8a-release.apk") -> Optional[str]:
    # Check backend data releases dir first
    candidate = os.path.join(RELEASES_DIR, filename)
    if os.path.exists(candidate):
        return candidate
    
    # Check frontend build directory
    candidate = os.path.join(FRONTEND_APK_DIR, filename)
    if os.path.exists(candidate):
        return candidate

    # Check universal release APK
    universal = os.path.join(FRONTEND_APK_DIR, "app-release.apk")
    if os.path.exists(universal):
        return universal

    return None

def _get_metadata() -> dict:
    if os.path.exists(METADATA_PATH):
        with open(METADATA_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {
            "latest_version": "1.0.0",
            "latest_version_code": 1,
            "minimum_supported_version": "1.0.0",
            "minimum_supported_code": 1,
            "release_notes": "Lokmangal Plant Operations platform release.",
            "apk_filename": "app-arm64-v8a-release.apk",
            "apk_sha256": "auto_computed",
            "release_date": "2026-11-18T17:00:00Z",
            "mandatory_update": False,
        }

    # Dynamically compute sha256 if file exists
    apk_path = _resolve_release_apk_path(data.get("apk_filename", "app-arm64-v8a-release.apk"))
    if apk_path and (data.get("apk_sha256") == "auto_computed" or not data.get("apk_sha256")):
        data["apk_sha256"] = _compute_sha256(apk_path)
    return data

@router.get("/check", response_model=UpdateCheckResponse, summary="Check for application update")
def check_for_updates(
    current_version_code: int = Query(..., description="Currently installed versionCode from the device", ge=0)
):
    metadata = _get_metadata()
    latest_code = metadata.get("latest_version_code", 1)
    has_update = latest_code > current_version_code
    is_mandatory = metadata.get("mandatory_update", False) or (
        current_version_code < metadata.get("minimum_supported_code", 1)
    )

    return UpdateCheckResponse(
        has_update=has_update,
        latest_version=metadata.get("latest_version", "1.0.0"),
        latest_version_code=latest_code,
        current_version_code=current_version_code,
        mandatory_update=is_mandatory,
        release_notes=metadata.get("release_notes", ""),
        apk_download_url="/api/v1/updates/download/latest",
        apk_sha256=metadata.get("apk_sha256", ""),
        release_date=metadata.get("release_date", ""),
    )

@router.get("/download/latest", summary="Securely download the latest release APK")
def download_latest_apk(
    abi: Optional[str] = Query("arm64-v8a", description="Target device ABI")
):
    metadata = _get_metadata()
    target_filename = f"app-{abi}-release.apk" if abi else metadata.get("apk_filename", "app-release.apk")
    apk_path = _resolve_release_apk_path(target_filename)
    
    if not apk_path or not os.path.exists(apk_path):
        # Fallback to general release APK
        apk_path = _resolve_release_apk_path(metadata.get("apk_filename", "app-release.apk"))

    if not apk_path or not os.path.exists(apk_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Release APK artifact is currently being compiled or not found."
        )

    return FileResponse(
        path=apk_path,
        filename=os.path.basename(apk_path),
        media_type="application/vnd.android.package-archive",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Content-Type-Options": "nosniff",
        }
    )

@router.get("/metadata", summary="Get current release metadata")
def get_release_metadata():
    return _get_metadata()

@router.put("/metadata", summary="Publish new release metadata (Restricted to Plant Head & C-Suite)")
def publish_release_metadata(
    payload: UpdateMetadataModel,
    user=Depends(require_roles(["role_c_suite", "role_plant_head"]))
):
    with open(METADATA_PATH, "w", encoding="utf-8") as f:
        json.dump(payload.model_dump(), f, indent=2)
    return {"status": "success", "metadata": payload.model_dump()}
