"""Stage 2: Risk — 100% deterministic, transparent rule engine (no LLM).

Rules:
- Flash Flood: 6h / 24h rainfall (mm) and wind gusts (km/h).
- Heatwave: current temperature / apparent temperature (°C).
- Smog: 24-hour average PM2.5 in µg/m³ (explicitly NOT US AQI).
- Water Scarcity (Demo Indicator): latest complete June–September rainfall vs.
  previous 10-year average (archive API), combined with verified local water reports.
- Missing/failed live data with no cache: returns "Data unavailable", NEVER "Low".
"""

from __future__ import annotations

from typing import Any

SEVERITY_RANK = {"Low": 0, "Moderate": 1, "High": 2, "Severe": 3}


def evaluate_risk(metrics: dict[str, Any], water_reports_count: int = 0) -> dict[str, Any]:
    """Evaluate all four hazards deterministically and return highest risk + reasons."""
    if not metrics:
        return {
            "risk_level": "Data unavailable",
            "primary_hazard": "unavailable",
            "is_demo_indicator": False,
            "reasons": [
                "Data unavailable: could not reach Open-Meteo and no cached reading exists yet for this location.",
            ],
            "all_hazards": {},
        }

    candidates: list[dict[str, Any]] = []

    temp_c = float(metrics.get("temperature_c", 0.0))
    feels_c = float(metrics.get("apparent_temperature_c", temp_c))
    rain_6h = float(metrics.get("rain_mm_next_6h", 0.0))
    rain_24h = float(metrics.get("rain_mm_24h", 0.0))
    gust_kmh = float(metrics.get("wind_gust_kmh", 0.0))
    pm2_5_24h = float(metrics.get("pm2_5_24h_avg_ugm3", metrics.get("pm2_5_ugm3", 0.0)))

    monsoon_cur = metrics.get("monsoon_current_mm")
    monsoon_avg = metrics.get("monsoon_10yr_avg_mm")
    monsoon_deficit = metrics.get("monsoon_deficit_pct")
    monsoon_year = metrics.get("monsoon_year")

    # 1. Flash Flood
    if rain_6h >= 60 or rain_24h >= 110:
        level = "Severe"
        reasons = [
            f"Heavy rainfall forecast: {rain_6h:.1f} mm in next 6h / {rain_24h:.1f} mm in 24h (Severe threshold: >=60 mm/6h or >=110 mm/24h).",
            f"Wind gusts around {gust_kmh:.0f} km/h may worsen drainage and treefall hazards.",
        ]
    elif rain_6h >= 35 or rain_24h >= 65:
        level = "High"
        reasons = [
            f"High rainfall forecast: {rain_6h:.1f} mm in next 6h / {rain_24h:.1f} mm in 24h (High threshold: >=35 mm/6h or >=65 mm/24h).",
        ]
    elif rain_6h >= 15 or rain_24h >= 30:
        level = "Moderate"
        reasons = [
            f"Moderate rain expected: {rain_6h:.1f} mm in next 6h / {rain_24h:.1f} mm in 24h.",
        ]
    else:
        level = "Low"
        reasons = []
    candidates.append(
        {"hazard": "flash_flood", "level": level, "reasons": reasons, "is_demo_indicator": False}
    )

    # 2. Heatwave
    effective_heat = max(temp_c, feels_c)
    if temp_c >= 44 or feels_c >= 47:
        level = "Severe"
        reasons = [
            f"Extreme heat: {temp_c:.1f}°C (feels like {feels_c:.1f}°C; Severe threshold: >=44°C or feels >=47°C).",
        ]
    elif temp_c >= 40 or feels_c >= 43:
        level = "High"
        reasons = [
            f"High heat stress: {temp_c:.1f}°C (feels like {feels_c:.1f}°C; High threshold: >=40°C or feels >=43°C).",
        ]
    elif effective_heat >= 36:
        level = "Moderate"
        reasons = [
            f"Elevated daytime heat: {temp_c:.1f}°C (feels like {feels_c:.1f}°C).",
        ]
    else:
        level = "Low"
        reasons = []
    candidates.append(
        {"hazard": "heatwave", "level": level, "reasons": reasons, "is_demo_indicator": False}
    )

    # 3. Smog — strictly 24-hour average PM2.5 in µg/m³ (NOT US AQI)
    if pm2_5_24h >= 250:
        level = "Severe"
        reasons = [
            f"Severe 24h average PM2.5: {pm2_5_24h:.1f} µg/m³ (Severe threshold: >=250 µg/m³; rule uses 24h PM2.5 average, not US AQI).",
        ]
    elif pm2_5_24h >= 120:
        level = "High"
        reasons = [
            f"High 24h average PM2.5: {pm2_5_24h:.1f} µg/m³ (High threshold: >=120 µg/m³; rule uses 24h PM2.5 average, not US AQI).",
        ]
    elif pm2_5_24h >= 60:
        level = "Moderate"
        reasons = [
            f"Moderate 24h average PM2.5: {pm2_5_24h:.1f} µg/m³ (Moderate threshold: >=60 µg/m³).",
        ]
    else:
        level = "Low"
        reasons = []
    candidates.append(
        {"hazard": "smog", "level": level, "reasons": reasons, "is_demo_indicator": False}
    )

    # 4. Water Scarcity — Demo Indicator: JJAS rainfall vs. 10-yr avg + citizen reports
    if monsoon_deficit is not None and monsoon_cur is not None and monsoon_avg is not None:
        deficit = float(monsoon_deficit)
        yr_label = f"{monsoon_year} " if monsoon_year else ""
        if deficit >= 40 and water_reports_count >= 2:
            level = "Severe"
            reasons = [
                f"Demo indicator: {yr_label}June–September rainfall ({float(monsoon_cur):.1f} mm) is {deficit:.1f}% below the 10-year average ({float(monsoon_avg):.1f} mm), with {water_reports_count} verified citizen water reports.",
            ]
        elif deficit >= 40 or (deficit >= 25 and water_reports_count >= 2):
            level = "High"
            reasons = [
                f"Demo indicator: {yr_label}June–September rainfall ({float(monsoon_cur):.1f} mm) is {deficit:.1f}% below the 10-year average ({float(monsoon_avg):.1f} mm), with {water_reports_count} verified citizen water report(s).",
            ]
        elif deficit >= 20 or water_reports_count >= 1:
            level = "Moderate"
            reasons = [
                f"Demo indicator: {yr_label}June–September rainfall ({float(monsoon_cur):.1f} mm vs 10-year avg {float(monsoon_avg):.1f} mm; {deficit:.1f}% deficit) with {water_reports_count} verified citizen water report(s).",
            ]
        else:
            level = "Low"
            reasons = []
    else:
        # Archive data temporarily unavailable — rely only on citizen water reports, marked clearly.
        if water_reports_count >= 3:
            level = "High"
            reasons = [
                f"Demo indicator: {water_reports_count} verified citizen water reports (10-year monsoon archive unavailable).",
            ]
        elif water_reports_count >= 1:
            level = "Moderate"
            reasons = [
                f"Demo indicator: {water_reports_count} verified citizen water report(s) (10-year monsoon archive unavailable).",
            ]
        else:
            level = "Low"
            reasons = []
    candidates.append(
        {
            "hazard": "water_scarcity",
            "level": level,
            "reasons": reasons,
            "is_demo_indicator": True,
        }
    )

    top = max(candidates, key=lambda c: SEVERITY_RANK[c["level"]])

    if top["level"] == "Low":
        monsoon_note = (
            f"JJAS rain {float(monsoon_cur):.1f} vs 10y avg {float(monsoon_avg):.1f} mm"
            if monsoon_cur is not None and monsoon_avg is not None
            else "10y monsoon archive unavailable"
        )
        return {
            "risk_level": "Low",
            "primary_hazard": "general",
            "is_demo_indicator": False,
            "reasons": [
                f"No hazard thresholds exceeded (temp {temp_c:.1f}°C, 24h rain {rain_24h:.1f} mm, 24h avg PM2.5 {pm2_5_24h:.1f} µg/m³, {monsoon_note}).",
            ],
            "all_hazards": {c["hazard"]: c["level"] for c in candidates},
        }

    return {
        "risk_level": top["level"],
        "primary_hazard": top["hazard"],
        "is_demo_indicator": top["is_demo_indicator"],
        "reasons": top["reasons"],
        "all_hazards": {c["hazard"]: c["level"] for c in candidates},
    }
