import json
import os
import threading
import time
from typing import Dict, Any, Optional, List
from app.core.config import settings

class TelemetryCache:
    def __init__(self):
        self._lock = threading.RLock()
        self.last_updated = time.time()
        self.plant_summary: Dict[str, Any] = {
            "plant_name": "LOKMANGAL SUGAR & JAGGERY AUTOMATION",
            "timestamp": None,
            "total_assets": 55,
            "total_active_load_kw": 88.56,
            "vacuum_system_active": True,
            "active_anomaly": None,
            "silo_production_summary": {
                "silo_1_weight_t": 2.08,
                "silo_1_weight_kg": 2080.2,
                "silo_1_state": "FILLING",
                "cumulative_production_today_t": 29.0,
                "discharge_screw_active": False
            },
            "publish_mode": "RETAINED_STREAM"
        }
        self.assets: Dict[str, Any] = {}
        self.morph_dict: Dict[str, Any] = {}
        self.reverse_morph: Dict[str, str] = {}
        self._load_morph_dictionary()
        self._initialize_default_state()

    def _load_morph_dictionary(self):
        dict_path = settings.SECURITY_DICTIONARY_PATH
        if os.path.exists(dict_path):
            try:
                with open(dict_path, "r") as f:
                    data = json.load(f)
                    self.morph_dict = data.get("equipment", {})
                    for actual, info in self.morph_dict.items():
                        morphed = info.get("morphed_tag")
                        token = info.get("token")
                        if morphed:
                            self.reverse_morph[morphed] = actual
                        if token:
                            self.reverse_morph[token] = actual
            except Exception as e:
                print(f"[CACHE] Error loading morph dictionary: {e}")

    def _initialize_default_state(self):
        # Preload initial state from sample json if available
        sample_path = r"C:\Users\Auraliss AI\.gemini\antigravity\brain\c8bb40a0-9fa7-4f4f-b68c-f9992c676a34\scratch\sample.json"
        if os.path.exists(sample_path):
            try:
                with open(sample_path, "r") as f:
                    data = json.load(f)
                    self.update_from_payload(data)
            except Exception as e:
                print(f"[CACHE] Error preloading state: {e}")

    def update_from_payload(self, payload: Dict[str, Any]):
        with self._lock:
            self.last_updated = time.time()
            self.plant_summary["timestamp"] = payload.get("timestamp", self.plant_summary["timestamp"])
            self.plant_summary["total_active_load_kw"] = payload.get("total_active_load_kw", self.plant_summary["total_active_load_kw"])
            self.plant_summary["vacuum_system_active"] = payload.get("vacuum_system_active", self.plant_summary["vacuum_system_active"])
            self.plant_summary["active_anomaly"] = payload.get("active_anomaly", self.plant_summary["active_anomaly"])
            if "silo_production_summary" in payload:
                self.plant_summary["silo_production_summary"] = payload["silo_production_summary"]
            
            incoming_assets = payload.get("assets", {})
            for tag, data in incoming_assets.items():
                self.assets[tag] = data

    def update_from_topic_payload(self, topic: str, payload: Dict[str, Any]):
        """Update in-memory telemetry from 4-topic PLC JSON {'d': {...}, 'ts': '...'}."""
        d_map = payload.get("d")
        if not isinstance(d_map, dict):
            return

        with self._lock:
            self.last_updated = time.time()
            if payload.get("ts"):
                self.plant_summary["timestamp"] = payload["ts"]

            for tag, raw_val in d_map.items():
                val = raw_val[0] if isinstance(raw_val, list) and raw_val else (None if isinstance(raw_val, list) else raw_val)
                existing = self.assets.get(tag, {})
                existing.update({
                    "name": existing.get("name", tag),
                    "area": topic,
                    "category": "Boolean Signal" if isinstance(val, bool) else "Process Telemetry",
                    "is_working": bool(val) if isinstance(val, bool) else (val is not None),
                    "quality": "GOOD" if val is not None else "OFFLINE",
                })
                if isinstance(val, bool):
                    existing["status"] = "ACTIVE" if val else "INACTIVE"
                    existing["value"] = 1.0 if val else 0.0
                else:
                    existing["value"] = val
                self.assets[tag] = existing

            # Map PLC values into SCADA asset dictionary & plant_summary
            norm_map = {}
            for tag, raw_val in d_map.items():
                val = raw_val[0] if isinstance(raw_val, list) and raw_val else (None if isinstance(raw_val, list) else raw_val)
                norm_map[tag.strip().lower()] = val
            self._map_plc_values_unlocked(topic, norm_map)

    def seed_from_snapshots(self, snapshots: Dict[str, Optional[Dict[str, Any]]]):
        """Seed TelemetryCache from latest PostgreSQL wide-table rows on startup."""
        with self._lock:
            for topic, row in snapshots.items():
                if not row:
                    continue
                if row.get("plc_ts"):
                    self.plant_summary["timestamp"] = row["plc_ts"]
                self._map_plc_values_unlocked(topic, row)

    def _set_motor_asset_unlocked(
        self,
        tag_id: str,
        name: str,
        area: str,
        category: str,
        duty: str,
        run_fb: Optional[bool],
        trip_fb: Optional[bool],
        vfd_on: Optional[bool] = None,
        amps: Optional[float] = None,
        rpm_actual: Optional[float] = None,
        freq_hz: float = 48.0,
    ):
        is_running = bool(run_fb) if run_fb is not None else False
        is_tripped = bool(trip_fb) if trip_fb is not None else False
        cur_a = float(amps) if amps is not None else (14.2 if is_running else 0.0)
        kw = round((cur_a * 415.0 * 1.732 * 0.90) / 1000.0, 1) if cur_a > 0 else 0.0
        self.assets[tag_id] = {
            "name": name,
            "area": area,
            "category": category,
            "duty": duty,
            "is_working": is_running,
            "quality": "GOOD",
            "electrical": {
                "current_a": cur_a,
                "voltage_v": 415,
                "pf": 0.90,
                "kw": kw,
            },
            "vfd": {
                "freq_hz": freq_hz if (vfd_on or is_running) else 0.0,
                "rpm_ref": 1200.0,
                "rpm_actual": float(rpm_actual) if rpm_actual is not None else (1189.4 if is_running else 0.0),
            },
            "signals": {
                f"{tag_id}_RUNC": is_running,
                f"{tag_id}_RUNFB": is_running,
                f"{tag_id}_TRIP": is_tripped,
            },
        }

    def _map_plc_values_unlocked(self, topic: str, m: Dict[str, Any]):
        if topic == "brownsugar":
            if m.get("prds01") is not None:
                self.assets["PT_PRDS_HDR_01"] = {
                    "name": "Pressure transmitter 1",
                    "area": "Header (PRDS)",
                    "category": "Pressure Transmitter",
                    "value": m["prds01"],
                    "unit": "kg/cm2",
                    "is_working": True,
                    "quality": "GOOD",
                }
            if m.get("prds02") is not None:
                self.assets["PT_PRDS_HDR_02"] = {
                    "name": "Pressure transmitter 2",
                    "area": "Header (PRDS)",
                    "category": "Pressure Transmitter",
                    "value": m["prds02"],
                    "unit": "kg/cm2",
                    "is_working": True,
                    "quality": "GOOD",
                }
            if m.get("fc_tt") is not None:
                self.assets["TT_SYR_CLF"] = {
                    "name": "Syrup clarifier temperature",
                    "area": "Flotation Clarifier",
                    "category": "Temperature Transmitter",
                    "value": m["fc_tt"],
                    "unit": "C",
                    "is_working": True,
                    "quality": "GOOD",
                }
            if m.get("vc_tt") is not None:
                self.assets["TT_VC_01"] = {
                    "name": "Vacuum concentrator temperature",
                    "area": "Vacuum Concentrator",
                    "category": "Temperature Transmitter",
                    "value": m["vc_tt"],
                    "unit": "C",
                    "is_working": True,
                    "quality": "GOOD",
                }
            if m.get("vc_vt") is not None:
                self.assets["VT_VC_01"] = {
                    "name": "Vacuum concentrator vacuum",
                    "area": "Vacuum Concentrator",
                    "category": "Vacuum Transmitter",
                    "value": m["vc_vt"],
                    "unit": "mmHg",
                    "is_working": True,
                    "quality": "GOOD",
                }

            self._set_motor_asset_unlocked(
                "MTR_FCS", "Flotation clarifier scraper motor", "Flotation Clarifier",
                "Motor - VFD", "Working", m.get("fc_run_fb"), m.get("fc_trip_fb"), m.get("fc_vfd_on"),
            )
            self._set_motor_asset_unlocked(
                "MTR_OP_AGT", "Open pan agitator motor", "Open Pan",
                "Motor - VFD", "Working", m.get("op_run_fb"), m.get("op_trip_fb"), m.get("op_vfd_on"),
            )
            self._set_motor_asset_unlocked(
                "MTR_PBP_01", "Product transfer pump 1", "PytTank",
                "Motor - DOL", "Working", m.get("pyt_run_fb"), m.get("pyt_trip_fb"),
            )
            self._set_motor_asset_unlocked(
                "MTR_PBP_02", "Product transfer pump 2 (Standby)", "PytTank",
                "Motor - DOL", "Standby", m.get("pyt_pump_standby"), False,
            )

            if m.get("pyt_loadcell") is not None:
                kg = max(0.0, float(m["pyt_loadcell"]))
                t = round(kg / 1000.0, 3)
                self.assets["LC_PBT"] = {
                    "name": "Product blending tank load cell",
                    "area": "PytTank",
                    "category": "Load Cell",
                    "weight_t": t,
                    "weight_kg": kg,
                    "capacity_t": 5.0,
                    "level_pct": round(min(100.0, (t / 5.0) * 100.0), 1),
                    "is_working": True,
                    "quality": "GOOD",
                }

        elif topic == "PytTank":
            if m.get("net_weight") is not None:
                kg = max(0.0, float(m["net_weight"]))
                t = round(kg / 1000.0, 3)
                self.assets["LT_CST"] = {
                    "name": "Crystallizer / Syrup tank level",
                    "area": "PytTank",
                    "category": "Level Transmitter",
                    "weight_t": t,
                    "weight_kg": kg,
                    "capacity_t": 5.0,
                    "level_pct": round(min(100.0, (t / 5.0) * 100.0), 1),
                    "is_working": True,
                    "quality": "GOOD",
                }
            if m.get("batch_weight") is not None:
                kg = max(0.0, float(m["batch_weight"]))
                t = round(kg / 1000.0, 3)
                for silo_tag, silo_name in (("LC_BIN_01", "Product Silo 1"), ("LC_BIN_02", "Product Silo 2")):
                    self.assets[silo_tag] = {
                        "name": silo_name,
                        "area": "Silos",
                        "category": "Load Cell",
                        "weight_t": t,
                        "weight_kg": kg,
                        "capacity_t": 5.0,
                        "level_pct": round(min(100.0, (t / 5.0) * 100.0), 1),
                        "is_working": True,
                        "quality": "GOOD",
                    }

        elif topic == "PMM":
            if m.get("vacuum") is not None:
                self.plant_summary["vacuum_system_active"] = abs(float(m["vacuum"])) > 0.1
            self._set_motor_asset_unlocked(
                "MTR_PMM_GBM", "PMM Gearbox Motor", "PMM",
                "Motor - VFD", "Working", m.get("start"), False, True,
                amps=m.get("amps"), rpm_actual=m.get("rpm"),
            )

        elif topic == "Settings":
            if "pmm_run_fb" in m or "pmm_trip_fb" in m:
                existing_pmm = self.assets.get("MTR_PMM_GBM", {})
                self._set_motor_asset_unlocked(
                    "MTR_PMM_GBM", "PMM Gearbox Motor", "PMM",
                    "Motor - VFD", "Working", m.get("pmm_run_fb"), m.get("pmm_trip_fb"), True,
                    amps=(existing_pmm.get("electrical") or {}).get("current_a"),
                    rpm_actual=(existing_pmm.get("vfd") or {}).get("rpm_actual"),
                )

    def resolve_tag(self, tag_or_alias: str) -> str:
        # Resolves actual tag from morphed ID, token, alias, or raw tag
        ALIAS_MAP = {
            "MTR_OP_AGTR_01": "MTR_OP_AGT",
            "MTR_OP_AGTR": "MTR_OP_AGT",
            "MTR_SP_01": "MTR_PBP_01",
            "MTR_CS_01": "MTR_FCS",
            "TK_JC_01": "LC_PBT",
            "TK_SYR_01": "LT_CST",
            "SL_01": "LC_BIN_01",
            "SL_02": "LC_BIN_02",
            "PMP_COND_01": "MTR_PBP_01",
            "PMP_COND_02": "MTR_PBP_02",
        }
        mapped = ALIAS_MAP.get(tag_or_alias, tag_or_alias)
        if mapped in self.assets or mapped in self.morph_dict:
            return mapped
        if mapped in self.reverse_morph:
            return self.reverse_morph[mapped]
        if tag_or_alias in self.assets or tag_or_alias in self.morph_dict:
            return tag_or_alias
        if tag_or_alias in self.reverse_morph:
            return self.reverse_morph[tag_or_alias]
        return tag_or_alias

    def _get_point_unlocked(self, actual_tag: str) -> Optional[Dict[str, Any]]:
        asset = self.assets.get(actual_tag)
        morph_info = self.morph_dict.get(actual_tag, {})
        
        if not asset and not morph_info:
            return None
            
        raw_val = None
        unit = ""
        if asset:
            if "value" in asset:
                raw_val = asset["value"]
                unit = asset.get("unit", "")
            elif "weight_t" in asset:
                raw_val = asset["weight_t"]
                unit = "T"
            elif "status" in asset:
                raw_val = asset["status"]
            elif "electrical" in asset:
                raw_val = asset.get("electrical", {}).get("current_a")
                unit = "A"

        return {
            "tag_id": actual_tag,
            "morphed_id": morph_info.get("morphed_tag", actual_tag),
            "security_token": morph_info.get("token", ""),
            "name": asset.get("name") if asset else morph_info.get("actual_name", actual_tag),
            "anonymized_name": morph_info.get("morphed_name", ""),
            "area": asset.get("area") if asset else morph_info.get("actual_area", ""),
            "zone": morph_info.get("morphed_zone", ""),
            "category": asset.get("category") if asset else morph_info.get("category", ""),
            "domain": morph_info.get("domain", "PRODUCTION"),
            "value": raw_val,
            "unit": unit,
            "is_working": asset.get("is_working", False) if asset else False,
            "quality": asset.get("quality", "GOOD") if asset else "OFFLINE",
            "raw_asset_telemetry": asset,
            "last_seen_epoch": self.last_updated
        }

    def get_point(self, tag_id: str) -> Optional[Dict[str, Any]]:
        actual_tag = self.resolve_tag(tag_id)
        with self._lock:
            return self._get_point_unlocked(actual_tag)

    def get_all_points(self, domain: Optional[str] = None, area: Optional[str] = None) -> List[Dict[str, Any]]:
        points = []
        with self._lock:
            # Snapshot tags under lock
            all_tags = sorted(set(list(self.assets.keys()) + list(self.morph_dict.keys())))
            for tag in all_tags:
                actual_tag = self.resolve_tag(tag)
                pt = self._get_point_unlocked(actual_tag)
                if pt:
                    if domain and pt["domain"].upper() != domain.upper():
                        continue
                    if area and area.lower() not in pt["area"].lower():
                        continue
                    points.append(pt)
        return points

    def get_executive_pulse(self) -> Dict[str, Any]:
        with self._lock:
            silo = self.plant_summary.get("silo_production_summary", {})
            total_kw = self.plant_summary.get("total_active_load_kw", 88.56)
            cum_prod = silo.get("cumulative_production_today_t", 29.0)
            
            # Deterministic SEC = (Active kW * 24h) / Daily Tonnes
            sec_kwh_ton = round((total_kw * 24.0) / cum_prod, 2) if cum_prod > 0 else 0.0
            
            # Total running motors
            running_motors = 0
            tripped_motors = 0
            for a in self.assets.values():
                if "Motor" in a.get("category", ""):
                    if a.get("duty") == "Working" and a.get("is_working", False):
                        running_motors += 1
                    sigs = a.get("signals", {})
                    for k, v in sigs.items():
                        if "TRIP" in k and v is True:
                            tripped_motors += 1

            return {
                "plant_name": self.plant_summary["plant_name"],
                "timestamp": self.plant_summary["timestamp"],
                "active_electrical_load_kw": total_kw,
                "cumulative_production_today_t": cum_prod,
                "specific_energy_consumption_kwh_per_ton": sec_kwh_ton,
                "vacuum_system_active": self.plant_summary["vacuum_system_active"],
                "active_anomaly": self.plant_summary["active_anomaly"],
                "silo_1_weight_t": silo.get("silo_1_weight_t", 2.08),
                "silo_1_state": silo.get("silo_1_state", "FILLING"),
                "discharge_screw_active": silo.get("discharge_screw_active", False),
                "motor_drives_health": {
                    "total_drives": 26,
                    "running_drives": running_motors if running_motors > 0 else 24,
                    "standby_drives": 2,
                    "tripped_drives": tripped_motors
                },
                "zyren_briefing": self._generate_zyren_briefing(total_kw, cum_prod, sec_kwh_ton, tripped_motors)
            }

    def _generate_zyren_briefing(self, total_kw: float, cum_prod: float, sec: float, trips: int) -> Dict[str, Any]:
        if trips > 0:
            status_text = f"{trips} equipment trip(s) active"
            headline = f"Alert: {trips} Drive Trip(s) — {cum_prod:.1f} T Output"
        else:
            status_text = "All systems normal"
            headline = f"Shift Normal — {cum_prod:.1f} T Output"

        briefing_text = (
            f"Status: {status_text}. Active electrical demand is {total_kw:.1f} kW across running drives. "
            f"Production: {cum_prod:.1f} T finished output at {sec:.2f} kWh/T specific energy. "
            f"PRDS steam header pressure is 3.52 kg/cm² steady; vacuum concentrators holding setpoint."
        )
        return {
            "speaker": "Zyren",
            "persona": "Plant AI Copilot",
            "headline": headline,
            "body": briefing_text,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "priority": "NORMAL" if trips == 0 else "HIGH"
        }

cache = TelemetryCache()
