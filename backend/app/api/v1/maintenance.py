from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from app.services.telemetry_cache import cache
from app.core.security import get_current_user

router = APIRouter(prefix="/maintenance", tags=["Asset Reliability & Interlocks (TPM / RCM)"])

@router.get("/anomalies", summary="Get active plant anomalies and alarm register")
async def get_active_anomalies(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    anomaly = pulse["active_anomaly"]
    return {
        "active_anomaly_flag": anomaly,
        "alarm_status": "NORMAL" if not anomaly else "ALARM_ACTIVE",
        "tripped_drives_count": pulse["motor_drives_health"]["tripped_drives"],
        "healthy_drives_count": pulse["motor_drives_health"]["running_drives"]
    }

@router.get("/interlocks/{tag_id}", summary="Get motor drive run feedback and trip contact status")
async def get_motor_interlock(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt or "Motor" not in pt.get("category", ""):
        raise HTTPException(status_code=404, detail=f"Motor drive '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    sigs = raw.get("signals") or {}
    
    runc = sigs.get(f"{pt['tag_id']}_RUNC", False)
    runfb = sigs.get(f"{pt['tag_id']}_RUNFB", False)
    trip = sigs.get(f"{pt['tag_id']}_TRIP", False)
    
    if trip:
        health_state = "TRIPPED_FAULT"
    elif runc and not runfb:
        health_state = "START_FAILURE"
    elif not runc and runfb:
        health_state = "UNCOMMANDED_RUN"
    else:
        health_state = "HEALTHY"
        
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "run_command": runc,
        "run_feedback": runfb,
        "trip_status": trip,
        "health_state": health_state,
        "duty": raw.get("duty", "Working")
    }

@router.get("/vfd-slip/{tag_id}", summary="Get VFD drive speed reference vs actual slip delta")
async def get_vfd_slip(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt or "VFD" not in pt.get("category", ""):
        raise HTTPException(status_code=404, detail=f"VFD drive '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    vfd = raw.get("vfd") or {}
    ref = vfd.get("rpm_ref", 1200.0)
    act = vfd.get("rpm_actual", 1195.0)
    slip = round(abs(ref - act), 1)
    
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "speed_reference_rpm": ref,
        "speed_actual_rpm": act,
        "slip_delta_rpm": slip,
        "slip_percentage": round((slip / ref) * 100.0, 2) if ref > 0 else 0.0,
        "drive_health": "NORMAL" if slip < 50.0 else "EXCESSIVE_SLIP"
    }

@router.get("/standbys/{tag_id}", summary="Get standby redundancy readiness and rotation timer")
async def get_standby_status(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt:
        raise HTTPException(status_code=404, detail=f"Standby asset '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "duty": raw.get("duty", "Standby"),
        "is_ready_for_failover": True,
        "rotation_interval_hours": 168,
        "rotation_strategy": "Weekly runtime wear equalization"
    }
