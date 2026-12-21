"""Open-Meteo response fixtures. Tests never contact third-party weather servers."""

from datetime import UTC, date, datetime, timedelta, timezone

import httpx
import pytest
from backend import config
from backend.pipeline import sense

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
def sources(public_client, monkeypatch: pytest.MonkeyPatch) -> dict:
    now = datetime.now(IST).replace(tzinfo=None, second=0, microsecond=0)
    at_hour = now.replace(minute=0)
    offsets = range(-24, 26)
    timestamps = [(at_hour + timedelta(hours=i)).isoformat(timespec="minutes") for i in offsets]
    # Extreme values outside the selected windows catch off-by-one errors in either direction.
    weather = {
        "utc_offset_seconds": 19800,
        "current": {
            "temperature_2m": 26,
            "apparent_temperature": 28,
            "time": now.isoformat(timespec="minutes"),
            "weather_code": 61,
            "precipitation": 0.3,
            "relative_humidity_2m": 85,
            "wind_speed_10m": 8,
            "wind_direction_10m": 215,
            "wind_gusts_10m": 14,
            "cloud_cover": 70,
            "is_day": 0,
        },
        "hourly": {
            "time": timestamps,
            "precipitation": [i if 1 <= i <= 24 else 400 for i in offsets],
        },
    }
    air = {
        "hourly": {
            "time": timestamps,
            "pm2_5": [18 if -23 <= i <= 0 else 300 for i in offsets],
        }
    }
    payloads = {sense.FORECAST_URL: weather, sense.AIR_QUALITY_URL: air}

    def fake_get(request: httpx.Request):
        url = str(request.url).split("?")[0]
        if url == sense.ARCHIVE_URL:
            # Failure of the optional archive must not erase the essential measurements.
            return httpx.Response(503)
        assert url in payloads
        return httpx.Response(200, json=payloads[url])

    base_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: base_client(transport=httpx.MockTransport(fake_get), **kwargs),
    )
    return payloads


def test_rain_forecast_uses_next_hours_and_pm25_uses_last_hours(sources: dict) -> None:
    metrics = sense._fetch_live_open_meteo(config.get_location("mumbai"))
    assert metrics["rain_mm_next_6h"] == 21
    assert metrics["rain_mm_24h"] == 300
    assert metrics["pm2_5_24h_avg_ugm3"] == 18
    assert metrics["weather_code"] == 61
    assert metrics["is_day"] == 0
    assert metrics["precipitation_mm"] == 0.3
    assert metrics["humidity_pct"] == 85
    assert metrics["wind_direction"] == 215
    assert "monsoon_deficit_pct" not in metrics
    observed = datetime.fromisoformat(metrics["observed_at"])
    assert timedelta(0) <= datetime.now(UTC) - observed < timedelta(minutes=2)


@pytest.mark.parametrize("fault", ["missing_rain", "missing_pm", "stale_current", "bad_humidity"])
def test_bad_or_stale_observations_never_imply_low_risk(sources: dict, fault: str) -> None:
    fc = sources[sense.FORECAST_URL]
    if fault == "missing_rain":
        fc["hourly"]["precipitation"][25] = None
    elif fault == "missing_pm":
        sources[sense.AIR_QUALITY_URL]["hourly"]["pm2_5"][24] = None
    elif fault == "bad_humidity":
        fc["current"]["relative_humidity_2m"] = 170
    else:
        old = datetime.fromisoformat(fc["current"]["time"]) - timedelta(hours=2)
        fc["current"]["time"] = old.isoformat(timespec="minutes")
    result = sense.sense(config.get_location("mumbai"))
    assert result["source"] == "unavailable"
    assert result["metrics"] == {}


def test_monsoon_comparison_uses_full_seasons_only() -> None:
    assert sense._target_monsoon_year(date(2026, 7, 22)) == 2025
    assert sense._target_monsoon_year(date(2026, 9, 29)) == 2025
    assert sense._target_monsoon_year(date(2026, 12, 21)) == 2026


def test_incomplete_monsoon_archive_is_not_used(public_client) -> None:
    target = sense._target_monsoon_year()
    dates = [
        (date(year, 6, 1) + timedelta(days=day)).isoformat()
        for year in range(target - 10, target + 1)
        for day in range(122)
    ]
    values = [2.0] * (10 * 122) + [1.0] * 122
    values[-1] = None

    def archive_response(_request):
        return httpx.Response(200, json={"daily": {"time": dates, "precipitation_sum": values}})

    with httpx.Client(transport=httpx.MockTransport(archive_response)) as http:
        location = config.get_location("pune")
        assert sense._fetch_monsoon_comparison(http, location) is None
        values[-1] = 1.0
        complete = sense._fetch_monsoon_comparison(http, location)
        assert complete["monsoon_deficit_pct"] == 50.0
        assert complete["monsoon_current_mm"] == 122.0
        assert complete["monsoon_10yr_avg_mm"] == 244.0


def test_observation_time_limits_cache_even_if_database_entry_is_new(public_client) -> None:
    from backend import db

    old = datetime.now(UTC) - timedelta(hours=2)
    with db.get_conn() as conn:
        db.save_snapshot(
            conn=conn,
            location="mumbai",
            source="live",
            is_simulated=False,
            scenario=None,
            raw_data={"temperature_c": 20, "observed_at": old.isoformat()},
        )
    result = sense.sense(config.get_location("mumbai"))
    assert result["source"] == "unavailable"
    assert not result["metrics"]
