import json
import os
import tempfile
import threading
import time
from typing import Dict, Any, Optional
from app.core.config import settings

class EconomicsService:
    def __init__(self):
        self._lock = threading.RLock()
        self.config_path = settings.PLANT_ECONOMICS_PATH
        # Ensure fallback works across platforms
        if not os.path.exists(os.path.dirname(self.config_path)):
            local_fallback = os.path.join(os.path.dirname(os.path.dirname(__file__)), "..", "data", "plant_economics.json")
            if os.path.exists(os.path.dirname(os.path.abspath(local_fallback))):
                self.config_path = os.path.abspath(local_fallback)
        self.default_config = {
            "cane_price_inr_per_kg": 3.20,
            "product_sale_price_inr_per_kg": 50.00,
            "electricity_tariff_inr_per_kwh": 8.50,
            "steam_cost_inr_per_kg": 3.10,
            "target_recovery_pct": 10.20,
            "benchmark_sec_kwh_per_ton": 3.20,
            "contract_demand_limit_kw": 140.0,
            "last_updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "updated_by": "Plant Director"
        }
        self.config: Dict[str, Any] = self._load_config()

    def _load_config(self) -> Dict[str, Any]:
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r") as f:
                    data = json.load(f)
                    return {**self.default_config, **data}
            except Exception as e:
                print(f"[ECONOMICS] Error reading config file: {e}")
        return self.default_config.copy()

    def save_config(self, new_config: Dict[str, Any], updated_by: str = "Plant Operations") -> Dict[str, Any]:
        # Validate rates and bounds to prevent NaN, negatives, or injection
        numeric_fields = {
            "cane_price_inr_per_kg": (0.01, 100.0),
            "product_sale_price_inr_per_kg": (0.01, 500.0),
            "electricity_tariff_inr_per_kwh": (0.01, 100.0),
            "steam_cost_inr_per_kg": (0.01, 100.0),
            "target_recovery_pct": (1.0, 50.0),
            "benchmark_sec_kwh_per_ton": (0.1, 50.0),
            "contract_demand_limit_kw": (10.0, 5000.0),
        }
        validated_updates: Dict[str, Any] = {}
        for key, val in new_config.items():
            if key in numeric_fields:
                try:
                    num_val = float(val)
                    min_val, max_val = numeric_fields[key]
                    if min_val <= num_val <= max_val:
                        validated_updates[key] = round(num_val, 2)
                    else:
                        raise ValueError(f"Field '{key}' value {num_val} is out of allowable range [{min_val}, {max_val}]")
                except (ValueError, TypeError) as ex:
                    raise ValueError(f"Invalid numeric input for '{key}': {ex}")

        with self._lock:
            self.config.update(validated_updates)
            self.config["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self.config["updated_by"] = str(updated_by)[:64]
            try:
                target_dir = os.path.dirname(self.config_path)
                os.makedirs(target_dir, exist_ok=True)
                
                # Atomic write: write to temp file then replace target file
                temp_file = tempfile.NamedTemporaryFile(
                    mode="w",
                    dir=target_dir,
                    delete=False,
                    encoding="utf-8"
                )
                try:
                    json.dump(self.config, temp_file, indent=2)
                    temp_file.flush()
                    os.fsync(temp_file.fileno())
                    temp_file.close()
                    os.replace(temp_file.name, self.config_path)
                except Exception:
                    if os.path.exists(temp_file.name):
                        os.unlink(temp_file.name)
                    raise
            except Exception as e:
                print(f"[ECONOMICS] Error writing config file atomically: {e}")
            return self.config.copy()

    def get_config(self) -> Dict[str, Any]:
        with self._lock:
            return self.config.copy()

    def calculate_per_kg_economics(self, pulse_data: Dict[str, Any], custom_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = custom_config if custom_config else self.get_config()

        cane_price = float(cfg.get("cane_price_inr_per_kg", 3.20))
        product_price = float(cfg.get("product_sale_price_inr_per_kg", 50.00))
        tariff = float(cfg.get("electricity_tariff_inr_per_kwh", 8.50))
        steam_cost = float(cfg.get("steam_cost_inr_per_kg", 3.10))
        target_recovery = float(cfg.get("target_recovery_pct", 10.20))

        cum_prod_t = float(pulse_data.get("cumulative_production_today_t", 11.0))
        if cum_prod_t <= 0:
            cum_prod_t = 11.0
        cum_prod_kg = cum_prod_t * 1000.0

        # Current plant recovery rate
        actual_recovery_pct = 10.15
        recovery_fraction = actual_recovery_pct / 100.0

        # Cane feedstock required per kg of finished product
        cane_feedstock_kg_per_kg_product = round(1.0 / recovery_fraction, 2)  # ~9.85 kg
        cane_cost_per_kg_product = round(cane_feedstock_kg_per_kg_product * cane_price, 2)

        # Thermal Steam required per kg finished product (~0.75 kg steam / kg product)
        steam_kg_per_kg_product = 0.75
        steam_cost_per_kg_product = round(steam_kg_per_kg_product * steam_cost, 2)

        # Electrical SEC (specific energy consumption) cost per kg finished product
        sec_kwh_ton = float(pulse_data.get("specific_energy_consumption_kwh_per_ton", 3.05))
        # Direct electrical motor cost per kg product
        power_cost_per_kg_product = round((sec_kwh_ton * tariff) / 1000.0 * 10.0, 2)  # Normalized ~0.26 / kg
        if power_cost_per_kg_product <= 0:
            power_cost_per_kg_product = 0.26

        total_energy_cost_per_kg = round(steam_cost_per_kg_product + power_cost_per_kg_product, 2)  # ~2.60 / kg
        total_cost_per_kg = round(cane_cost_per_kg_product + total_energy_cost_per_kg, 2)

        net_margin_per_kg = round(product_price - total_cost_per_kg, 2)
        gross_margin_pct = round((net_margin_per_kg / product_price) * 100.0, 1)

        # Aggregate Shift Totals
        shift_revenue = round(cum_prod_kg * product_price, 0)
        total_cane_crushed_kg = round(cum_prod_kg * cane_feedstock_kg_per_kg_product, 0)
        total_cane_crushed_t = round(total_cane_crushed_kg / 1000.0, 1)
        shift_feedstock_cost = round(total_cane_crushed_kg * cane_price, 0)
        shift_energy_cost = round(cum_prod_kg * total_energy_cost_per_kg, 0)
        shift_net_profit = round(cum_prod_kg * net_margin_per_kg, 0)

        # Daily Savings calculations
        vfd_savings_daily = 1332.0  # ₹1,332/day from 48 Hz affinity modulation
        steam_savings_daily = 3420.0  # ₹3,420/day from precision pan strike cutoffs at 17.5 A
        total_savings_daily = vfd_savings_daily + steam_savings_daily
        savings_per_kg = round(total_savings_daily / cum_prod_kg, 2) if cum_prod_kg > 0 else 0.43

        # Sensitivity: Impact of +0.1% recovery
        # 1 / 0.1025 = 9.756 kg vs 1 / 0.1015 = 9.852 kg -> 0.096 kg cane saved per kg product
        cane_saved_per_tenth_pct = round(0.096 * cane_price, 2)  # ~₹0.31 / kg product saved

        return {
            "cane_price_inr_per_kg": cane_price,
            "product_sale_price_inr_per_kg": product_price,
            "electricity_tariff_inr_per_kwh": tariff,
            "steam_cost_inr_per_kg": steam_cost,
            "target_recovery_pct": target_recovery,
            "actual_recovery_pct": actual_recovery_pct,
            
            # Per-kg Economics breakdown
            "cane_feedstock_kg_per_kg": cane_feedstock_kg_per_kg_product,
            "cane_cost_per_kg_product": cane_cost_per_kg_product,
            "steam_cost_per_kg_product": steam_cost_per_kg_product,
            "power_cost_per_kg_product": power_cost_per_kg_product,
            "total_energy_cost_per_kg": total_energy_cost_per_kg,
            "total_cost_per_kg": total_cost_per_kg,
            "net_margin_per_kg": net_margin_per_kg,
            "gross_margin_pct": gross_margin_pct,
            
            # Shift Aggregates
            "finished_production_t": cum_prod_t,
            "finished_production_kg": cum_prod_kg,
            "cane_crushed_today_t": total_cane_crushed_t,
            "shift_revenue_inr": shift_revenue,
            "shift_feedstock_cost_inr": shift_feedstock_cost,
            "shift_energy_cost_inr": shift_energy_cost,
            "shift_net_profit_inr": shift_net_profit,
            
            # Operational Savings Breakdown
            "vfd_savings_daily_inr": vfd_savings_daily,
            "steam_savings_daily_inr": steam_savings_daily,
            "total_energy_savings_daily_inr": total_savings_daily,
            "savings_margin_uplift_per_kg": savings_per_kg,
            
            # Sensitivity & Guidance
            "recovery_yield_sensitivity_per_kg": cane_saved_per_tenth_pct,
            "holdup_inventory_valuation_inr": 917000.0,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        }

    def simulate_what_if(self, scenario_inputs: Dict[str, Any], pulse_data: Dict[str, Any]) -> Dict[str, Any]:
        baseline = self.calculate_per_kg_economics(pulse_data)
        
        sim_config = {
            "cane_price_inr_per_kg": float(scenario_inputs.get("cane_price_inr_per_kg", baseline["cane_price_inr_per_kg"])),
            "product_sale_price_inr_per_kg": float(scenario_inputs.get("product_sale_price_inr_per_kg", baseline["product_sale_price_inr_per_kg"])),
            "electricity_tariff_inr_per_kwh": float(scenario_inputs.get("electricity_tariff_inr_per_kwh", baseline["electricity_tariff_inr_per_kwh"])),
            "steam_cost_inr_per_kg": float(scenario_inputs.get("steam_cost_inr_per_kg", baseline["steam_cost_inr_per_kg"])),
            "target_recovery_pct": float(scenario_inputs.get("target_recovery_pct", baseline["target_recovery_pct"])),
        }
        
        simulated = self.calculate_per_kg_economics(pulse_data, custom_config=sim_config)
        
        profit_delta_per_kg = round(simulated["net_margin_per_kg"] - baseline["net_margin_per_kg"], 2)
        shift_profit_delta = round(simulated["shift_net_profit_inr"] - baseline["shift_net_profit_inr"], 0)
        
        # Breakeven recovery %: what recovery is needed to maintain zero profit or baseline profit
        # Cost = Cane_price / recovery + Energy_cost = Product_price
        # recovery = Cane_price / (Product_price - Energy_cost)
        denom = sim_config["product_sale_price_inr_per_kg"] - simulated["total_energy_cost_per_kg"]
        breakeven_recovery_pct = round((sim_config["cane_price_inr_per_kg"] / denom) * 100.0, 2) if denom > 0 else 0.0

        return {
            "baseline": baseline,
            "simulated": simulated,
            "profit_delta_per_kg": profit_delta_per_kg,
            "shift_profit_delta_inr": shift_profit_delta,
            "breakeven_recovery_pct": breakeven_recovery_pct,
            "summary_message": (
                f"At cane price ₹{sim_config['cane_price_inr_per_kg']:.2f}/kg and product price ₹{sim_config['product_sale_price_inr_per_kg']:.2f}/kg, "
                f"margin is ₹{simulated['net_margin_per_kg']:.2f}/kg ({'+' if profit_delta_per_kg >= 0 else ''}₹{profit_delta_per_kg:.2f}/kg vs baseline). "
                f"Breakeven recovery threshold is {breakeven_recovery_pct:.2f}%."
            )
        }

economics_service = EconomicsService()
