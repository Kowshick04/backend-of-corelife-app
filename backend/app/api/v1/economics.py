from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Body, HTTPException, status
from app.services.economics_service import economics_service
from app.services.telemetry_cache import cache
from app.core.security import get_current_user, require_roles

router = APIRouter(prefix="/economics", tags=["Plant Economics & Per-Kg Margins"])

# Only C-Suite and Plant Head can modify factory baseline rates
require_economics_admin = require_roles(["role_c_suite", "role_plant_head"])

@router.get("/config", summary="Get plant cost configuration and baseline rates in INR/kg")
async def get_economics_config(current_user: dict = Depends(get_current_user)):
    return {
        "status": "success",
        "config": economics_service.get_config()
    }

@router.put("/config", summary="Update plant baseline rates (e.g. cane procurement or grid tariff)")
async def update_economics_config(
    payload: Dict[str, Any] = Body(...),
    current_user: dict = Depends(require_economics_admin)
):
    try:
        updated = economics_service.save_config(payload, updated_by=current_user.get("username", "Plant Operations"))
        return {
            "status": "success",
            "message": "Plant economics configuration updated successfully",
            "config": updated
        }
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )

@router.get("/live-margin", summary="Get real-time shift profit and unit economics in INR/kg")
async def get_live_margin(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    report = economics_service.calculate_per_kg_economics(pulse)
    return {
        "status": "success",
        "report": report
    }

@router.post("/simulate", summary="Run a What-If sensitivity scenario without modifying factory baseline")
async def simulate_what_if(
    scenario: Dict[str, Any] = Body(...),
    current_user: dict = Depends(get_current_user)
):
    pulse = cache.get_executive_pulse()
    simulation = economics_service.simulate_what_if(scenario, pulse)
    return {
        "status": "success",
        "simulation": simulation
    }
