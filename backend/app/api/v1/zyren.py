from fastapi import APIRouter, Depends
from app.services.telemetry_cache import cache
from app.core.security import get_current_user

router = APIRouter(prefix="/zyren", tags=["Zyren Plant AI"])

@router.get("/briefing", summary="Get Zyren's shift operations briefing")
async def get_zyren_briefing(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    briefing = pulse["zyren_briefing"]
    return {
        "status": "success",
        "briefing": briefing,
        "recipient": current_user["username"],
        "category": "plant_operations",
        "metrics_snapshot": {
            "tonnage": pulse["cumulative_production_today_t"],
            "power_demand_kw": pulse["active_electrical_load_kw"],
            "sec_kwh_t": pulse["specific_energy_consumption_kwh_per_ton"],
            "vacuum_state": "ACTIVE" if pulse["vacuum_system_active"] else "INACTIVE",
            "tripped_drives": pulse["motor_drives_health"]["tripped_drives"]
        }
    }

@router.get("/pulse", summary="Get combined plant operations telemetry pulse for mobile home screen")
async def get_executive_pulse(current_user: dict = Depends(get_current_user)):
    return cache.get_executive_pulse()
