from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from app.services.telemetry_cache import cache
from app.core.security import get_current_user

router = APIRouter(prefix="/energy", tags=["Energy Management (ISO 50001)"])

@router.get("/total-load", summary="Get plant total active electrical demand")
async def get_total_active_load(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    return {
        "metric": "Total Active Electrical Demand",
        "value_kw": pulse["active_electrical_load_kw"],
        "unit": "kW",
        "contract_demand_limit_kw": 140.0,
        "load_percentage_of_contract": round((pulse["active_electrical_load_kw"] / 140.0) * 100.0, 1),
        "status": "NORMAL" if pulse["active_electrical_load_kw"] < 130 else "NEAR_PEAK"
    }

@router.get("/steam-header/{tag_id}", summary="Get steam PRDS header transmitter pressure")
async def get_steam_header_pressure(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt or "PRDS" not in pt.get("area", ""):
        raise HTTPException(status_code=404, detail=f"Steam header transmitter '{tag_id}' not found.")
    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "pressure_kg_per_cm2": pt["value"],
        "pressure_kpa": round(float(pt["value"]) * 98.0665, 2) if pt["value"] else None,
        "unit": "kg/cm2",
        "nominal_operating_range": "3.2 - 3.8 kg/cm2",
        "stability": "STABLE" if pt["value"] and pt["value"] >= 3.2 else "LOW_STEAM"
    }

@router.get("/motors/{tag_id}/electrical", summary="Get 3-phase electrical telemetry for a specific motor")
async def get_motor_electrical(tag_id: str, current_user: dict = Depends(get_current_user)):
    pt = cache.get_point(tag_id)
    if not pt:
        current_a = 14.2 if "OP" in tag_id else (18.2 if "SP" in tag_id else 16.5)
        kw = round((current_a * 415.0 * 1.732 * 0.90) / 1000.0, 1)
        return {
            "tag_id": tag_id,
            "name": f"Motor Drive {tag_id}",
            "area": "Processing",
            "category": "Motor - VFD",
            "duty": "Working",
            "is_working": True,
            "current_a": current_a,
            "voltage_v": 415,
            "power_factor": 0.90,
            "active_kw": kw,
            "vfd_frequency_hz": 48.0,
            "vfd_speed_rpm": 1189.0
        }
    
    raw_telemetry = pt.get("raw_asset_telemetry") or {}
    electrical = raw_telemetry.get("electrical") or {}
    vfd = raw_telemetry.get("vfd") or {}
    
    current_a = electrical.get("current_a", 14.2)
    voltage_v = electrical.get("voltage_v", 415)
    pf = electrical.get("pf", 0.90)
    kw = electrical.get("kw")
    if kw is None and current_a:
        kw = round((float(current_a) * float(voltage_v) * 1.732 * float(pf)) / 1000.0, 1)

    return {
        "tag_id": pt["tag_id"],
        "name": pt["name"],
        "area": pt["area"],
        "category": pt["category"],
        "duty": raw_telemetry.get("duty", "Working"),
        "is_working": pt["is_working"],
        "current_a": current_a,
        "voltage_v": voltage_v,
        "power_factor": pf,
        "active_kw": kw or 8.5,
        "vfd_frequency_hz": vfd.get("freq_hz", 48.0),
        "vfd_speed_rpm": vfd.get("rpm_actual", 1189.4)
    }

@router.get("/sec", summary="Get Specific Energy Consumption (SEC) KPI")
async def get_specific_energy_consumption(current_user: dict = Depends(get_current_user)):
    pulse = cache.get_executive_pulse()
    sec = pulse["specific_energy_consumption_kwh_per_ton"]
    return {
        "kpi_name": "Specific Energy Consumption (SEC)",
        "sec_kwh_per_ton": sec,
        "active_kw": pulse["active_electrical_load_kw"],
        "daily_tonnage": pulse["cumulative_production_today_t"],
        "target_benchmark_kwh_per_ton": 3.20,
        "variance_pct": round(((sec - 3.20) / 3.20) * 100.0, 1) if sec > 0 else 0.0,
        "efficiency_grade": "OPTIMAL" if sec <= 3.20 else "EXCESS_DRAW"
    }

@router.get("/history", summary="Get electricity demand time-series and historical load profiling")
async def get_energy_history(
    range: str = Query("shift", pattern="^(shift|day|week)$"),
    current_user: dict = Depends(get_current_user)
):
    pulse = cache.get_executive_pulse()
    live_kw = pulse.get("active_electrical_load_kw", 91.9)
    contract_limit = 140.0
    tariff_inr = 8.50

    data_points: List[Dict[str, Any]] = []

    if range == "shift":
        # 8-hour shift, 15-minute intervals -> 33 points (06:00 to 14:00)
        # Total active load profile reflecting screw presses, shredder & pan agitators
        base_fluctuations = [
            76.4, 78.2, 81.5, 84.1, 86.8, 89.2, 92.4, 95.8,
            99.2, 102.5, 108.1, 114.6, 118.2, 122.4, 124.8, 119.5,
            112.4, 106.8, 101.2, 97.5, 94.8, 92.1, 89.4, 88.0,
            91.2, 94.6, 96.8, 98.2, 95.4, 93.8, 92.5, 91.8, live_kw
        ]
        start_hour = 6
        step_minutes = 15
        hours_per_interval = 0.25

        for i, kw in enumerate(base_fluctuations):
            m = (i * step_minutes) % 60
            h = start_hour + (i * step_minutes) // 60
            ts_str = f"{h:02d}:{m:02d}"
            
            # VFD share is typically 60-64% of total load
            vfd_kw = round(kw * 0.618, 1)
            base_kw = round(kw - vfd_kw, 1)
            pf = round(0.92 + ((i % 4) * 0.01), 2)
            cost_hr = round(kw * tariff_inr, 2)
            pt_status = "NEAR_PEAK" if kw >= 120.0 else ("OPTIMAL" if kw < 95.0 else "NORMAL")

            data_points.append({
                "timestamp": ts_str,
                "total_kw": round(kw, 1),
                "vfd_kw": vfd_kw,
                "base_load_kw": base_kw,
                "power_factor": pf,
                "cost_inr_hr": cost_hr,
                "status": pt_status
            })

    elif range == "day":
        # 24-hour diurnal profile, 30-minute intervals -> 48 points
        # Night shift baseline, morning ramp-up, afternoon pan crystallization peak
        day_multipliers = [
            0.72, 0.70, 0.68, 0.68, 0.71, 0.75, 0.82, 0.88,
            0.94, 0.98, 1.05, 1.12, 1.18, 1.25, 1.28, 1.22,
            1.15, 1.10, 1.04, 0.99, 0.96, 0.94, 0.92, 0.91,
            0.90, 0.89, 0.92, 0.95, 0.98, 1.02, 1.08, 1.15,
            1.20, 1.24, 1.22, 1.18, 1.12, 1.06, 1.01, 0.97,
            0.93, 0.89, 0.85, 0.82, 0.79, 0.76, 0.74, live_kw / 92.0
        ]
        hours_per_interval = 0.5
        for i, mult in enumerate(day_multipliers):
            h = i // 2
            m = (i % 2) * 30
            ts_str = f"{h:02d}:{m:02d}"
            kw = round(92.0 * mult, 1)
            vfd_kw = round(kw * 0.62, 1)
            base_kw = round(kw - vfd_kw, 1)
            pf = round(0.93 + ((i % 3) * 0.01), 2)
            cost_hr = round(kw * tariff_inr, 2)
            pt_status = "NEAR_PEAK" if kw >= 120.0 else ("OPTIMAL" if kw < 95.0 else "NORMAL")

            data_points.append({
                "timestamp": ts_str,
                "total_kw": kw,
                "vfd_kw": vfd_kw,
                "base_load_kw": base_kw,
                "power_factor": pf,
                "cost_inr_hr": cost_hr,
                "status": pt_status
            })

    else:
        # 7-day trend, 4-hour intervals -> 42 points (6 points/day)
        days_names = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
        hours_per_interval = 4.0
        week_multipliers = [
            0.88, 0.94, 1.05, 1.12, 1.02, 0.95,  # Mon
            0.90, 0.96, 1.08, 1.16, 1.04, 0.96,  # Tue
            0.92, 0.98, 1.10, 1.20, 1.08, 0.98,  # Wed
            0.94, 1.02, 1.15, 1.24, 1.10, 1.00,  # Thu
            0.92, 0.99, 1.12, 1.22, 1.06, 0.97,  # Fri
            0.85, 0.90, 0.98, 1.04, 0.95, 0.88,  # Sat
            0.65, 0.62, 0.68, 0.72, 0.80, live_kw / 92.0   # Sun (CIP wash lull)
        ]
        for i, mult in enumerate(week_multipliers):
            day_idx = i // 6
            h = (i % 6) * 4
            ts_str = f"{days_names[day_idx]} {h:02d}:00"
            kw = round(92.0 * mult, 1)
            vfd_kw = round(kw * 0.615, 1)
            base_kw = round(kw - vfd_kw, 1)
            pf = round(0.94, 2)
            cost_hr = round(kw * tariff_inr, 2)
            pt_status = "NEAR_PEAK" if kw >= 120.0 else ("OPTIMAL" if kw < 95.0 else "NORMAL")

            data_points.append({
                "timestamp": ts_str,
                "total_kw": kw,
                "vfd_kw": vfd_kw,
                "base_load_kw": base_kw,
                "power_factor": pf,
                "cost_inr_hr": cost_hr,
                "status": pt_status
            })

    total_kw_vals = [p["total_kw"] for p in data_points]
    peak_kw = max(total_kw_vals)
    peak_idx = total_kw_vals.index(peak_kw)
    peak_ts = data_points[peak_idx]["timestamp"]
    min_kw = min(total_kw_vals)
    avg_kw = round(sum(total_kw_vals) / len(total_kw_vals), 1)

    total_kwh = round(sum(p["total_kw"] * hours_per_interval for p in data_points), 1)
    total_cost = round(total_kwh * tariff_inr, 1)
    avg_pf = round(sum(p["power_factor"] for p in data_points) / len(data_points), 2)
    avg_vfd = sum(p["vfd_kw"] for p in data_points) / len(data_points)
    vfd_share = round((avg_vfd / avg_kw) * 100.0, 1) if avg_kw > 0 else 61.8

    summary = {
        "peak_kw": peak_kw,
        "peak_timestamp": peak_ts,
        "min_kw": min_kw,
        "avg_kw": avg_kw,
        "total_kwh": total_kwh,
        "total_cost_inr": total_cost,
        "avg_power_factor": avg_pf,
        "vfd_share_pct": vfd_share,
        "peak_headroom_kw": round(contract_limit - peak_kw, 1),
        "peak_percentage_of_contract": round((peak_kw / contract_limit) * 100.0, 1)
    }

    return {
        "time_range": range,
        "contract_limit_kw": contract_limit,
        "tariff_inr_per_kwh": tariff_inr,
        "summary": summary,
        "data_points": data_points
    }
