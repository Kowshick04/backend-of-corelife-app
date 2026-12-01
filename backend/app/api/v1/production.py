from typing import Optional, List, Dict, Any
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.services.telemetry_cache import cache
from app.core.security import get_current_user

router = APIRouter(prefix="/production", tags=["Production & Batch Execution (ISA-95)"])

@router.get("/plan/calendar", summary="Get monthly production plan calendar and shift schedules")
async def get_production_plan_calendar(
    year: int = Query(2026, ge=2024, le=2030),
    month: int = Query(11, ge=1, le=12),
    current_user: dict = Depends(get_current_user)
):
    pulse = cache.get_executive_pulse()
    today_actual = pulse.get("cumulative_production_today_t", 29.0)

    # Days count for selected month
    if month in [1, 3, 5, 7, 8, 10, 12]:
        total_days = 31
    elif month == 2:
        total_days = 29 if year % 4 == 0 else 28
    else:
        total_days = 30

    month_names = [
        "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
        "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"
    ]
    month_name = f"{month_names[month - 1]} {year}"

    # Day 1 weekday: Monday=0, Sunday=6
    first_weekday = date(year, month, 1).weekday()

    days: List[Dict[str, Any]] = []
    daily_target = 35.0
    accumulated_actual = 0.0
    on_target_count = 0
    below_target_count = 0
    maintenance_count = 0
    scheduled_count = 0

    current_day = 17 if (year == 2026 and month == 11) else 15

    for d in range(1, total_days + 1):
        day_date = f"{year}-{month:02d}-{d:02d}"
        
        if d < current_day:
            # Past completed days
            if d in [8, 22]:  # Scheduled CIP / maintenance wash
                status_str = "MAINTENANCE"
                actual = 0.0
                cane = 0.0
                recovery = 0.0
                brix = 0.0
                sec = 0.0
                hours = 0.0
                maintenance_count += 1
                shifts = [
                    {"shift": "Shift A (06:00-14:00)", "lead": "S. Patil", "planned_t": 0.0, "actual_t": 0.0, "cane_crushed_t": 0.0, "brix": 0.0, "status": "CIP_CLEANING"},
                    {"shift": "Shift B (14:00-22:00)", "lead": "R. Jadhav", "planned_t": 0.0, "actual_t": 0.0, "cane_crushed_t": 0.0, "brix": 0.0, "status": "BOILER_MAINT"},
                    {"shift": "Shift C (22:00-06:00)", "lead": "M. Shinde", "planned_t": 0.0, "actual_t": 0.0, "cane_crushed_t": 0.0, "brix": 0.0, "status": "INSPECTION"},
                ]
            else:
                # Deterministic pattern for past days
                actual_variance = [1.2, 0.8, -2.1, 1.9, 0.4, -0.6, 1.8, 0.0, 2.1, -1.4, 1.6, 3.4, 0.9, -1.8, 1.2, 0.7][(d - 1) % 16]
                actual = round(daily_target + actual_variance, 1)
                cane = round(actual * 9.95, 1)
                recovery = round((actual / cane) * 100.0, 2)
                brix = round(71.8 + ((d % 5) * 0.25), 1)
                sec = round(3.18 - ((d % 4) * 0.04), 2)
                hours = 23.8
                accumulated_actual += actual
                
                if actual >= daily_target:
                    status_str = "ON_TARGET"
                    on_target_count += 1
                elif actual >= 28.0:
                    status_str = "ACCEPTABLE"
                    on_target_count += 1
                else:
                    status_str = "BELOW_TARGET"
                    below_target_count += 1

                shift_a = round(actual * 0.35, 1)
                shift_b = round(actual * 0.37, 1)
                shift_c = round(actual - shift_a - shift_b, 1)
                shifts = [
                    {"shift": "Shift A (06:00-14:00)", "lead": "S. Patil", "planned_t": 11.7, "actual_t": shift_a, "cane_crushed_t": round(shift_a * 10.0, 1), "brix": brix, "status": "COMPLETED"},
                    {"shift": "Shift B (14:00-22:00)", "lead": "R. Jadhav", "planned_t": 11.7, "actual_t": shift_b, "cane_crushed_t": round(shift_b * 9.9, 1), "brix": round(brix + 0.3, 1), "status": "COMPLETED"},
                    {"shift": "Shift C (22:00-06:00)", "lead": "M. Shinde", "planned_t": 11.6, "actual_t": shift_c, "cane_crushed_t": round(shift_c * 10.1, 1), "brix": round(brix - 0.2, 1), "status": "COMPLETED"},
                ]
        elif d == current_day:
            # Current active production day
            actual = round(today_actual, 1)
            cane = round(actual * 10.0, 1)
            recovery = 10.0
            brix = 72.4
            sec = 3.05
            hours = 16.5
            accumulated_actual += actual
            status_str = "ON_TARGET" if actual >= 25.0 else "IN_PROGRESS"
            on_target_count += 1
            
            shifts = [
                {"shift": "Shift A (06:00-14:00)", "lead": "S. Patil", "planned_t": 11.7, "actual_t": 12.3, "cane_crushed_t": 122.0, "brix": 72.2, "status": "COMPLETED"},
                {"shift": "Shift B (14:00-22:00)", "lead": "R. Jadhav", "planned_t": 11.7, "actual_t": 12.8, "cane_crushed_t": 127.0, "brix": 72.8, "status": "COMPLETED"},
                {"shift": "Shift C (22:00-06:00)", "lead": "M. Shinde", "planned_t": 11.6, "actual_t": round(actual - 25.1, 1) if actual > 25.1 else 3.9, "cane_crushed_t": 41.0, "brix": 72.0, "status": "IN_PROGRESS"},
            ]
        else:
            # Future planned schedule
            if d == 28:
                status_str = "MAINTENANCE"
                actual = None
                cane = 0.0
                recovery = 0.0
                brix = 0.0
                sec = 0.0
                hours = 0.0
                maintenance_count += 1
                shifts = [
                    {"shift": "Shift A (06:00-14:00)", "lead": "Engineering", "planned_t": 0.0, "actual_t": None, "cane_crushed_t": 0.0, "brix": 0.0, "status": "SCHEDULED_OVERHAUL"},
                    {"shift": "Shift B (14:00-22:00)", "lead": "Engineering", "planned_t": 0.0, "actual_t": None, "cane_crushed_t": 0.0, "brix": 0.0, "status": "SCHEDULED_OVERHAUL"},
                    {"shift": "Shift C (22:00-06:00)", "lead": "Operations", "planned_t": 0.0, "actual_t": None, "cane_crushed_t": 0.0, "brix": 0.0, "status": "LINE_STARTUP"},
                ]
            else:
                status_str = "SCHEDULED"
                actual = None
                cane = 350.0
                recovery = 10.0
                brix = 72.0
                sec = 3.20
                hours = 24.0
                scheduled_count += 1
                shifts = [
                    {"shift": "Shift A (06:00-14:00)", "lead": "S. Patil", "planned_t": 11.7, "actual_t": None, "cane_crushed_t": 117.0, "brix": 72.0, "status": "PLANNED"},
                    {"shift": "Shift B (14:00-22:00)", "lead": "R. Jadhav", "planned_t": 11.7, "actual_t": None, "cane_crushed_t": 117.0, "brix": 72.0, "status": "PLANNED"},
                    {"shift": "Shift C (22:00-06:00)", "lead": "M. Shinde", "planned_t": 11.6, "actual_t": None, "cane_crushed_t": 116.0, "brix": 72.0, "status": "PLANNED"},
                ]

        days.append({
            "day": d,
            "date": day_date,
            "day_of_week": (first_weekday + d - 1) % 7,  # 0=Mon, 6=Sun
            "planned_target_t": daily_target,
            "actual_output_t": actual,
            "variance_t": round(actual - daily_target, 1) if actual is not None else None,
            "status": status_str,
            "cane_crushed_t": cane,
            "recovery_pct": recovery,
            "average_brix": brix,
            "sec_kwh_per_ton": sec,
            "operating_hours": hours,
            "shifts": shifts
        })

    working_days = total_days - maintenance_count
    monthly_target = round(working_days * daily_target, 1)
    pacing_pct = round((accumulated_actual / (current_day * daily_target)) * 100.0, 1) if current_day > 0 else 100.0

    return {
        "year": year,
        "month": month,
        "month_name": month_name,
        "first_weekday": first_weekday,
        "total_days": total_days,
        "current_day": current_day,
        "daily_target_t": daily_target,
        "monthly_target_t": monthly_target,
        "accumulated_actual_t": round(accumulated_actual, 1),
        "pacing_pct": pacing_pct,
        "on_target_days": on_target_count,
        "below_target_days": below_target_count,
        "maintenance_days": maintenance_count,
        "scheduled_days": scheduled_count,
        "days": days
    }

@router.get("/summary", summary="Get plant production summary & daily pacing")
async def get_production_summary(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    silo_t = pulse["silo_1_weight_t"]
    return {
        "cumulative_production_today_t": pulse["cumulative_production_today_t"],
        "daily_shift_target_t": 35.0,
        "target_achievement_pct": round((pulse["cumulative_production_today_t"] / 35.0) * 100.0, 1),
        "silo_1_weight_t": silo_t,
        "silo_1_capacity_t": 5.0,
        "silo_1_fill_pct": round((silo_t / 5.0) * 100.0, 1),
        "silo_1_state": pulse["silo_1_state"],
        "discharge_screw_active": pulse["discharge_screw_active"]
    }

@router.get("/silos/{tag_id}", summary="Get Silo mass balance and live weight")
async def get_silo_point(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt or "Silo" not in pt.get("area", ""):
        raise HTTPException(status_code=404, detail=f"Silo load cell '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "weight_tonnes": raw.get("weight_t", pt.get("value")),
        "weight_kg": raw.get("weight_kg"),
        "capacity_tonnes": raw.get("capacity_t", 5.0),
        "fill_percentage": raw.get("level_pct"),
        "quality": pt["quality"]
    }

@router.get("/tanks/{tag_id}", summary="Get intermediate tank load cell mass balance")
async def get_tank_point(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    cat = pt.get("category", "") if pt else ""
    if not pt or ("Load Cell" not in cat and "Level Transmitter" not in cat):
        raise HTTPException(status_code=404, detail=f"Tank load cell '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "net_weight_t": raw.get("weight_t", pt.get("value")),
        "capacity_t": raw.get("capacity_t", 5.0),
        "fill_percentage": raw.get("level_pct"),
        "quality": pt["quality"]
    }

@router.get("/process-variables/{tag_id}", summary="Get critical quality variable (Temperature or Vacuum)")
async def get_process_variable(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt:
        raise HTTPException(status_code=404, detail=f"Process variable '{tag_id}' not found.")
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "category": pt["category"],
        "value": pt["value"],
        "unit": pt["unit"],
        "quality": pt["quality"]
    }

@router.get("/valves/{tag_id}", summary="Get automated valve routing position & feedback")
async def get_valve_point(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt or "Valve" not in pt.get("category", ""):
        raise HTTPException(status_code=404, detail=f"Auto valve '{tag_id}' not found.")
    
    raw = pt.get("raw_asset_telemetry") or {}
    sigs = raw.get("signals") or {}
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "size_type": raw.get("size", "Butterfly"),
        "medium": raw.get("medium", "Syrup"),
        "status": raw.get("status", "CLOSED"),
        "open_command": sigs.get(f"{pt['tag_id']}_OPENC", False),
        "open_feedback": sigs.get(f"{pt['tag_id']}_OPENFB", False),
        "close_feedback": sigs.get(f"{pt['tag_id']}_CLOSEFB", True)
    }
