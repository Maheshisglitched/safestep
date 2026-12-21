"""Stage 1: Sense — Live Open-Meteo Forecast, Air Quality & 10-Year Monsoon Archive.

- Forecast API: current temp/feels-like/gusts + hourly precipitation (next 6h & 24h).
- Air Quality API: hourly PM2.5 (µg/m³) -> 24-hour average.
- Archive API: last fully available June–September (JJAS) rainfall vs. average of previous 10 years.
- On timeout/failure: falls back to last cached LIVE snapshot (never simulated) with its age.
- With no live cache: returns source="unavailable" (never defaults to Low risk).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta, timezone
from math import isfinite
from typing import Any

import httpx

LOGGER = logging.getLogger(__name__)
HTTP_HEADERS = {"User-Agent": "SafeStep/2.1 (+https://github.com/Maheshisglitched/safestep)"}

from backend.config import OPEN_METEO_TIMEOUT_SECONDS
from backend.db import (
    get_conn,
    get_latest_live_snapshot,
    get_monsoon_cache,
    save_monsoon_cache,
)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"

SIMULATED_SCENARIOS: dict[str, dict[str, Any]] = {
    "flash_flood": {
        "weather_code": 63,
        "is_day": 1,
        "humidity_pct": 94,
        "wind_kmh": 33,
        "wind_direction": 235,
        "precipitation_mm": 3.4,
        "cloud_cover": 100,
        "temperature_c": 27.5,
        "apparent_temperature_c": 31.0,
        "rain_mm_next_6h": 72.0,
        "rain_mm_24h": 118.0,
        "wind_gust_kmh": 54.0,
        "pm2_5_24h_avg_ugm3": 32.0,
        "monsoon_current_mm": 640.0,
        "monsoon_10yr_avg_mm": 580.0,
        "monsoon_deficit_pct": -10.3,
        "monsoon_year": 2026,
    },
    "heatwave": {
        "weather_code": 0,
        "is_day": 1,
        "humidity_pct": 24,
        "wind_kmh": 12,
        "wind_direction": 235,
        "precipitation_mm": 0,
        "cloud_cover": 5,
        "temperature_c": 44.5,
        "apparent_temperature_c": 47.0,
        "rain_mm_next_6h": 0.0,
        "rain_mm_24h": 0.0,
        "wind_gust_kmh": 18.0,
        "pm2_5_24h_avg_ugm3": 68.0,
        "monsoon_current_mm": 420.0,
        "monsoon_10yr_avg_mm": 480.0,
        "monsoon_deficit_pct": 12.5,
        "monsoon_year": 2026,
    },
    "smog": {
        "weather_code": 45,
        "is_day": 1,
        "humidity_pct": 64,
        "wind_kmh": 5,
        "wind_direction": 235,
        "precipitation_mm": 0,
        "cloud_cover": 52,
        "temperature_c": 21.0,
        "apparent_temperature_c": 21.0,
        "rain_mm_next_6h": 0.0,
        "rain_mm_24h": 0.0,
        "wind_gust_kmh": 8.0,
        "pm2_5_24h_avg_ugm3": 265.0,
        "monsoon_current_mm": 500.0,
        "monsoon_10yr_avg_mm": 520.0,
        "monsoon_deficit_pct": 3.8,
        "monsoon_year": 2026,
    },
    "water_scarcity": {
        "weather_code": 1,
        "is_day": 1,
        "humidity_pct": 27,
        "wind_kmh": 12,
        "wind_direction": 235,
        "precipitation_mm": 0,
        "cloud_cover": 12,
        "temperature_c": 36.0,
        "apparent_temperature_c": 37.5,
        "rain_mm_next_6h": 0.0,
        "rain_mm_24h": 0.0,
        "wind_gust_kmh": 16.0,
        "pm2_5_24h_avg_ugm3": 55.0,
        "monsoon_current_mm": 210.0,
        "monsoon_10yr_avg_mm": 480.0,
        "monsoon_deficit_pct": 56.3,
        "monsoon_year": 2026,
    },
}


# Separate current sky conditions from future rain and the seasonal indicator.
_mild = {
    **SIMULATED_SCENARIOS["water_scarcity"],
    "monsoon_current_mm": 480.0,
    "monsoon_deficit_pct": 0.0,
    "temperature_c": 28.0,
    "apparent_temperature_c": 30.0,
    "humidity_pct": 52,
    "weather_code": 0,
    "pm2_5_24h_avg_ugm3": 23.0,
}
SIMULATED_SCENARIOS.update(
    {
        "clear": _mild,
        "night": {**_mild, "is_day": 0, "temperature_c": 23, "apparent_temperature_c": 24},
        "cloudy": {**_mild, "weather_code": 3, "cloud_cover": 94},
        "storm": {
            **SIMULATED_SCENARIOS["flash_flood"],
            "weather_code": 95,
            "is_day": 0,
            "wind_gust_kmh": 69,
            "rain_mm_next_6h": 46,
            "rain_mm_24h": 86,
        },
        "wind": {
            **_mild,
            "weather_code": 2,
            "wind_kmh": 48,
            "wind_gust_kmh": 64,
            "rain_mm_next_6h": 19,
            "rain_mm_24h": 34,
        },
    }
)


def compute_cache_age_minutes(fetched_at_iso: str) -> int:
    """Return age in whole minutes between fetched_at_iso (UTC) and now."""
    ts = datetime.fromisoformat(fetched_at_iso.replace("Z", "+00:00"))
    delta = datetime.now(UTC) - ts
    return max(0, int(delta.total_seconds() // 60))


def _target_monsoon_year(today: date | None = None) -> int:
    d = today or date.today()
    # Compare only full seasons. Allow a week for archive publication.
    return d.year if d >= date(d.year, 10, 8) else d.year - 1


def _sum_jjas_rainfall(times: list[str], values: list[float | None]) -> dict[int, float]:
    """Group daily precipitation_sum by year for June–September (months 6..9)."""
    totals: dict[int, float] = {}
    for t_str, val in zip(times, values, strict=False):
        if val is None or len(t_str) < 7:
            continue
        year = int(t_str[:4])
        month = int(t_str[5:7])
        if 6 <= month <= 9:
            totals[year] = totals.get(year, 0.0) + float(val)
    return totals


def _fetch_monsoon_comparison(
    client: httpx.Client,
    location: dict[str, Any],
) -> dict[str, Any] | None:
    """Fetch or read cached JJAS rainfall vs. previous 10-year average."""
    target_year = _target_monsoon_year()

    with get_conn() as conn:
        cached = get_monsoon_cache(conn, location["id"])
        if (
            cached
            and cached["years_used"] == 10
            and int(cached["monsoon_year"]) == target_year
            and cached["fetched_at"][:10] >= f"{target_year}-10-08"
        ):
            return {
                "monsoon_year": int(cached["monsoon_year"]),
                "monsoon_current_mm": float(cached["current_mm"]),
                "monsoon_10yr_avg_mm": float(cached["avg_10yr_mm"]),
                "monsoon_deficit_pct": float(cached["deficit_pct"]),
            }

    start_year = target_year - 10
    end_date = f"{target_year}-09-30"
    params = {
        "latitude": location["lat"],
        "longitude": location["lon"],
        "start_date": f"{start_year}-06-01",
        "end_date": end_date,
        "daily": "precipitation_sum",
        "timezone": location["timezone"],
    }
    resp = client.get(ARCHIVE_URL, params=params)
    resp.raise_for_status()
    daily = resp.json().get("daily", {})
    times = daily.get("time", [])
    values = daily.get("precipitation_sum", [])
    full_days = {
        t
        for t, v in zip(times, values, strict=True)
        if v is not None and isfinite(v) and v >= 0 and "06" <= t[5:7] <= "09"
    }
    # Each season spans June 1 to September 30 inclusive, even in leap years.
    expected = {
        (date(y, 6, 1) + timedelta(days=i)).isoformat()
        for y in range(start_year, target_year + 1)
        for i in range(122)
    }
    if full_days != expected or len(set(times)) != len(times):
        return None
    totals = _sum_jjas_rainfall(times, values)

    prev_years = [totals[y] for y in range(start_year, target_year) if y in totals]
    if not prev_years or target_year not in totals:
        return None

    current_mm = round(totals[target_year], 1)
    avg_10yr_mm = round(sum(prev_years) / len(prev_years), 1)
    if avg_10yr_mm <= 0:
        return None
    deficit_pct = round(((avg_10yr_mm - current_mm) / avg_10yr_mm) * 100.0, 1)

    with get_conn() as conn:
        save_monsoon_cache(
            conn=conn,
            location=location["id"],
            monsoon_year=target_year,
            current_mm=current_mm,
            avg_10yr_mm=avg_10yr_mm,
            deficit_pct=deficit_pct,
            years_used=len(prev_years),
        )

    return {
        "monsoon_year": target_year,
        "monsoon_current_mm": current_mm,
        "monsoon_10yr_avg_mm": avg_10yr_mm,
        "monsoon_deficit_pct": deficit_pct,
    }


def _hourly_window(
    hourly: dict[str, Any], key: str, current: datetime, future: bool
) -> list[float]:
    """Require 24 consecutive valid samples, anchored at current local hour.

    Open-Meteo timestamp T labels precipitation during the preceding hour,
    so forecast rain starts at T+1. PM2.5 uses T-23 through T inclusive.
    """
    samples = {
        datetime.fromisoformat(stamp): value
        for stamp, value in zip(hourly["time"], hourly[key], strict=True)
    }
    anchor = current.replace(minute=0, second=0, microsecond=0)
    hours = range(1, 25) if future else range(-23, 1)
    window = [samples.get(anchor + timedelta(hours=h)) for h in hours]
    if any(v is None or not isfinite(v) or v < 0 for v in window):
        raise ValueError(f"Incomplete or invalid {key} series")
    return [float(v) for v in window]


def _fetch_live_open_meteo(location: dict[str, Any]) -> dict[str, Any]:
    """Fetch live forecast, 24h average PM2.5, and monsoon archive comparison concurrently."""
    timeout = httpx.Timeout(OPEN_METEO_TIMEOUT_SECONDS)
    archive_timeout = httpx.Timeout(min(4.0, OPEN_METEO_TIMEOUT_SECONDS))

    def _get_json(url: str, params: dict[str, Any], client_timeout: httpx.Timeout) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                with httpx.Client(timeout=client_timeout, headers=HTTP_HEADERS) as client:
                    resp = client.get(url, params=params)
                    if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                        time.sleep(0.8)
                        continue
                    resp.raise_for_status()
                    return resp.json()
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError(f"Failed to fetch {url}")

    def _get_forecast() -> dict[str, Any]:
        return _get_json(
            FORECAST_URL,
            {
                "latitude": location["lat"],
                "longitude": location["lon"],
                "current": (
                    "temperature_2m,apparent_temperature,precipitation,wind_gusts_10m,"
                    "weather_code,is_day,relative_humidity_2m,wind_speed_10m,"
                    "wind_direction_10m,cloud_cover"
                ),
                "hourly": "precipitation",
                "forecast_days": 2,
                "timezone": location["timezone"],
            },
            timeout,
        )

    def _get_air_quality() -> dict[str, Any]:
        return _get_json(
            AIR_QUALITY_URL,
            {
                "latitude": location["lat"],
                "longitude": location["lon"],
                "hourly": "pm2_5",
                "past_days": 1,
                "forecast_days": 1,
                "timezone": location["timezone"],
            },
            timeout,
        )

    def _get_monsoon() -> dict[str, Any] | None:
        try:
            with httpx.Client(timeout=archive_timeout, headers=HTTP_HEADERS) as client:
                return _fetch_monsoon_comparison(client, location)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        fc_future = pool.submit(_get_forecast)
        aq_future = pool.submit(_get_air_quality)
        monsoon_future = pool.submit(_get_monsoon)

        fc = fc_future.result()
        current = fc.get("current", {})
        local = datetime.fromisoformat(current["time"])
        offset = timezone(timedelta(seconds=int(fc.get("utc_offset_seconds", 19800))))
        observed = local.replace(tzinfo=offset).astimezone(UTC)
        age = datetime.now(UTC) - observed
        if age < timedelta(minutes=-5) or age >= timedelta(minutes=60):
            raise ValueError("Current weather observation is not fresh")
        hourly_precip = _hourly_window(fc["hourly"], "precipitation", local, True)
        rain_6h = round(sum(hourly_precip[:6]), 1)
        rain_24h = round(sum(hourly_precip[:24]), 1)

        aq = aq_future.result()
        recent_24 = _hourly_window(aq["hourly"], "pm2_5", local, False)
        pm2_5_24h_avg = round(sum(recent_24) / len(recent_24), 1)

        # Optional historical archive must never stall current weather retrieval.
        try:
            monsoon = monsoon_future.result(timeout=0.5)
        except Exception:
            monsoon = None

    metrics: dict[str, Any] = {
        "observed_at": observed.isoformat().replace("+00:00", "Z"),
        "temperature_c": float(current["temperature_2m"]),
        "apparent_temperature_c": float(current["apparent_temperature"]),
        "weather_code": int(current["weather_code"]),
        "is_day": int(current["is_day"]),
        "humidity_pct": float(current["relative_humidity_2m"]),
        "wind_kmh": float(current["wind_speed_10m"]),
        "wind_direction": float(current["wind_direction_10m"]),
        "cloud_cover": current.get("cloud_cover"),
        "precipitation_mm": float(current["precipitation"]),
        "rain_mm_next_6h": rain_6h,
        "rain_mm_24h": rain_24h,
        "wind_gust_kmh": float(current["wind_gusts_10m"]),
        "pm2_5_24h_avg_ugm3": pm2_5_24h_avg,
    }
    if any(isinstance(v, (float, int)) and not isfinite(v) for v in metrics.values()):
        raise ValueError("Invalid weather measurement")
    if not (
        0 <= metrics["humidity_pct"] <= 100
        and metrics["is_day"] in (0, 1)
        and 0 <= metrics["wind_direction"] <= 360
        and metrics["wind_kmh"] >= 0
        and metrics["wind_gust_kmh"] >= 0
        and metrics["precipitation_mm"] >= 0
    ):
        raise ValueError("Weather measurement outside range")
    if monsoon:
        metrics.update(monsoon)
    return metrics


def sense(location: dict[str, Any], simulate_scenario: str | None = None) -> dict[str, Any]:
    """Return sensor metrics: simulated, live Open-Meteo, cached live, or unavailable."""
    if simulate_scenario:
        if simulate_scenario not in SIMULATED_SCENARIOS:
            raise ValueError(f"Unknown simulation scenario: {simulate_scenario}")
        return {
            "location": location["id"],
            "source": "simulated",
            "is_simulated": True,
            "scenario": simulate_scenario,
            "metrics": dict(SIMULATED_SCENARIOS[simulate_scenario]),
            "cache_age_minutes": None,
            "cached_at": None,
        }

    try:
        metrics = _fetch_live_open_meteo(location)
        return {
            "location": location["id"],
            "source": "live",
            "is_simulated": False,
            "scenario": None,
            "metrics": metrics,
            "cache_age_minutes": 0,
            "cached_at": None,
        }
    except Exception as exc:
        LOGGER.warning(
            "Live weather fetch failed for %s (%s: %s)",
            location["id"],
            type(exc).__name__,
            exc,
        )
        with get_conn() as conn:
            cached = get_latest_live_snapshot(conn, location["id"])
        if (
            cached
            and compute_cache_age_minutes(
                cached["metrics"].get("observed_at") or cached["fetched_at"]
            )
            < 60
        ):
            age_min = compute_cache_age_minutes(cached["fetched_at"])
            return {
                "location": location["id"],
                "source": "cached",
                "is_simulated": False,
                "scenario": None,
                "metrics": cached["metrics"],
                "cache_age_minutes": age_min,
                "cached_at": cached["fetched_at"],
            }
        return {
            "location": location["id"],
            "source": "unavailable",
            "is_simulated": False,
            "scenario": None,
            "metrics": {},
            "cache_age_minutes": None,
            "cached_at": None,
        }
