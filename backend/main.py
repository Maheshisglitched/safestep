"""SafeStep FastAPI application (local safety demonstration)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from collections import deque
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import config
from backend.config import (
    COORDINATOR_PIN,
    DEMO_SMS_NUMBER,
    FRONTEND_DIR,
    get_location,
    get_location_map,
    load_india_regions,
    load_locations,
    load_playbook,
)
from backend.db import (
    count_recent_water_reports,
    get_conn,
    init_db,
    log_audit,
    save_snapshot,
    serialize_audit,
    serialize_community_report,
    serialize_help_request,
    serialize_plan,
    serialize_volunteer,
    serialize_watch_event,
    utc_now_iso,
)
from backend.pipeline.communicator import build_template_messages, plan_and_communicate
from backend.pipeline.planner import (
    build_role_action_ids,
    get_allowed_actions,
    resolve_actions,
    select_actions,
    select_actions_for_role,
    validate_action_ids,
)
from backend.pipeline.risk import evaluate_risk
from backend.pipeline.sense import compute_cache_age_minutes, sense
from backend.pipeline.volunteers import (
    find_best_nearby_volunteer,
    get_volunteer_map,
    load_volunteers,
    suggest_volunteer,
)
from backend.pipeline.watch_agent import WatchBusy, due, get_watch_status, run_watch_cycle, schedule
from backend.schemas import (
    CommunityReportCreate,
    CommunityReportDecisionRequest,
    CoordinatorDecisionRequest,
    HelpRequestCreate,
    HelpRequestDetailsUpdate,
    HelpRequestUpdate,
    PipelineRunRequest,
    PracticeResource,
    SafeCheckinRequest,
    VolunteerAssignRequest,
    VolunteerRegisterRequest,
    VolunteerTaskRespondRequest,
)


async def _watch_loop() -> None:
    """Background loop that checks all locations every WATCH_INTERVAL_SECONDS."""
    while True:
        await asyncio.sleep(1)
        if not due():
            continue
        try:
            await asyncio.to_thread(run_watch_cycle, _execute_pipeline, "timer")
        except WatchBusy:
            continue
        except Exception as exc:
            logging.getLogger(__name__).warning("Watch cycle failed (%s)", type(exc).__name__)


def _watch_mode() -> str:
    if config.IS_VERCEL:
        return "serverless-cron" if config.CRON_SECRET else "manual-only"
    enabled = os.getenv("WATCH_AGENT_ENABLED", "true").lower() != "false"
    return "background-loop" if enabled else "disabled"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    watch_enabled = (
        not config.IS_VERCEL and os.getenv("WATCH_AGENT_ENABLED", "true").lower() != "false"
    )
    schedule(watch_enabled)
    task = asyncio.create_task(_watch_loop()) if watch_enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="SafeStep API", version="2.1.0", lifespan=lifespan)

if (FRONTEND_DIR).exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.middleware("http")
async def private_api(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/") or path in ("/coordinator", "/volunteer"):
        response.headers["Cache-Control"] = "no-store"
    elif path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


_attempts: dict[str, deque[float]] = {}
_attempt_lock = Lock()
_refresh_locks: dict[str, Lock] = {}
_refresh_locks_guard = Lock()
_auto_assign_enabled = False
_auto_assign_lock = Lock()


def _location_refresh_lock(location: str) -> Lock:
    with _refresh_locks_guard:
        lock = _refresh_locks.get(location)
        if lock is None:
            lock = Lock()
            _refresh_locks[location] = lock
        return lock


def _pin_configured() -> bool:
    pin = (COORDINATOR_PIN or "").strip()
    return bool(pin and pin != "change-me-local-pin")


def require_coordinator(
    request: Request,
    x_coordinator_pin: str | None = Header(default=None, alias="X-Coordinator-Pin"),
) -> str:
    """Fail closed, with a short retry limit for the single-process local console."""
    if not _pin_configured():
        raise HTTPException(
            status_code=503, detail="Set COORDINATOR_PIN in .env and restart SafeStep."
        )
    expected = (COORDINATOR_PIN or "").strip()
    provided = (x_coordinator_pin or "").strip()
    peer = request.client.host if request.client else "local"
    now = monotonic()
    with _attempt_lock:
        recent = _attempts.setdefault(peer, deque())
        while recent and recent[0] <= now - 60:
            recent.popleft()
        if len(recent) >= 8:
            raise HTTPException(
                status_code=429,
                detail="Too many attempts. Retry after one minute.",
                headers={"Retry-After": "60"},
            )
        if not secrets.compare_digest(expected.encode(), provided.encode()):
            if provided:
                recent.append(now)
            raise HTTPException(status_code=401, detail="Invalid or missing coordinator PIN.")
        _attempts.pop(peer, None)
    return "coordinator"


def require_volunteer(
    x_volunteer_token: str | None = Header(default=None, alias="X-Volunteer-Token"),
) -> dict[str, Any]:
    """Verify private, revocable volunteer access token server-side."""
    tok = (x_volunteer_token or "").strip()
    if not tok:
        raise HTTPException(status_code=401, detail="Volunteer access token required.")
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT * FROM volunteers
            WHERE access_token = ? AND verified = 1 AND revoked = 0
            """,
            (tok,),
        ).fetchone()
    if not row:
        raise HTTPException(
            status_code=401, detail="Invalid, unverified, or revoked volunteer link."
        )
    return serialize_volunteer(row, include_token=False)


def _expire_timed_out_assignments(conn) -> None:
    """Return unaccepted assignments older than 3 minutes back to the coordinator."""
    now = utc_now_iso()
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    expired = conn.execute(
        """
        SELECT id, location, assigned_volunteer_id, assigned_volunteer_name
        FROM help_requests
        WHERE status IN ('assigned', 'dispatched')
          AND volunteer_response = 'pending'
          AND assignment_expires_at IS NOT NULL
          AND assignment_expires_at <= ?
        """,
        (now,),
    ).fetchall()
    for row in expired:
        conn.execute(
            """
            UPDATE help_requests
            SET status = 'new',
                assigned_volunteer_id = NULL,
                assigned_volunteer_name = NULL,
                assigned_at = NULL,
                assignment_expires_at = NULL,
                volunteer_response = 'timed_out',
                updated_at = ?
            WHERE id = ?
            """,
            (now, row["id"]),
        )
        log_audit(
            conn=conn,
            actor="system",
            action="volunteer_assignment_timed_out",
            entity_type="help_request",
            entity_id=row["id"],
            details={
                "location": row["location"],
                "volunteer_id": row["assigned_volunteer_id"],
            },
        )


def _enrich_with_location(item: dict[str, Any]) -> dict[str, Any]:
    loc = get_location_map().get(item["location"])
    if loc:
        item["location_name"] = loc["name"]
        item["location_state"] = loc["state"]
    else:
        item["location_name"] = item["location"]
        item["location_state"] = ""
    return item


def _expire_plans(conn) -> None:
    """Expire drafts and published alerts, without implying an all-clear."""
    conn.execute(
        """UPDATE plans SET status='expired'
        WHERE status IN ('pending_approval','published') AND expires_at <= ?""",
        (utc_now_iso(),),
    )


def _inactive_plan(location, status="unavailable", simulated=False, prior=None):
    """No metrics or recommendations from an expired, rejected or cancelled alert."""
    reason = {
        "expired": "This plan expired. Current risk is unknown.",
        "cancelled": "The coordinator cancelled this plan. Current risk is unknown.",
        "rejected": "This plan was rejected. Current risk is unknown.",
    }.get(status, "No simulation for this city." if simulated else "Current data unavailable.")
    now = utc_now_iso()
    prior = prior or {}
    action_ids = select_actions("general")
    messages = build_template_messages(
        location["name"], "Data unavailable", "unavailable", [reason], action_ids
    )
    return {
        "id": prior.get("id"),
        "location": location["id"],
        "location_name": location["name"],
        "location_state": location["state"],
        "risk_level": "Data unavailable",
        "primary_hazard": "unavailable",
        "is_demo_indicator": False,
        "reasons": [reason],
        "action_ids": action_ids,
        "messages": messages,
        "template_messages": messages,
        "status": status,
        "is_simulated": simulated,
        "scenario": None,
        "data_source": "unavailable",
        "used_gemini": False,
        "planner_reason": None,
        "fallback_reason": reason,
        "pipeline_steps": [],
        "reviewer_note": None,
        "cache_age_minutes": None,
        "cached_at": None,
        "created_at": prior.get("created_at", now),
        "reviewed_at": None,
        "published_at": None,
        "observed_at": prior.get("observed_at"),
        "expires_at": prior.get("expires_at"),
        "stale": True,
        "metrics": {},
    }


def _execute_pipeline(
    location_id: str,
    simulate_scenario: str | None = None,
    *,
    gemini_only_on_change: bool = False,
    prev_risk: str | None = None,
    prev_hazard: str | None = None,
) -> dict[str, Any]:
    location = get_location(location_id)
    if not location:
        raise HTTPException(status_code=400, detail=f"Unknown location: {location_id}")

    sensed = sense(location, simulate_scenario=simulate_scenario)
    now = utc_now_iso()

    with get_conn() as conn:
        # Keep slow network calls outside any SQLite write transaction.
        water_reports = 0 if simulate_scenario else count_recent_water_reports(conn, location["id"])
        observed_at = sensed["metrics"].get("observed_at") or sensed.get("cached_at") or now
        expires_at = (
            (datetime.fromisoformat(observed_at) + timedelta(hours=1))
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
        risk = evaluate_risk(sensed["metrics"], water_reports_count=water_reports)
        risk_unchanged = (
            gemini_only_on_change
            and prev_risk == risk["risk_level"]
            and prev_hazard == risk["primary_hazard"]
        )
        if (
            risk_unchanged
            or risk["primary_hazard"] == "unavailable"
            or sensed["source"] == "cached"
        ):
            eff_hazard = (
                "general" if risk["primary_hazard"] == "unavailable" else risk["primary_hazard"]
            )
            fb_ids = select_actions(eff_hazard, count=3)
            tpl_msgs = build_template_messages(
                location_name=location["name"],
                risk_level=risk["risk_level"],
                primary_hazard=risk["primary_hazard"],
                reasons=risk["reasons"],
                action_ids=fb_ids,
            )
            comm = {
                "action_ids": fb_ids,
                "messages": tpl_msgs,
                "template_messages": tpl_msgs,
                "used_gemini": False,
                "planner_reason": None,
                "fallback_reason": (
                    "Data unavailable — skipped Gemini."
                    if risk["primary_hazard"] == "unavailable"
                    else "Skipped Gemini: cached evidence or unchanged risk."
                ),
            }
        else:
            comm = plan_and_communicate(
                location_name=location["name"],
                risk_level=risk["risk_level"],
                primary_hazard=risk["primary_hazard"],
                reasons=risk["reasons"],
            )
        action_ids = comm["action_ids"]
        role_action_ids = build_role_action_ids(
            primary_hazard=risk["primary_hazard"],
            preferred_ids=action_ids,
            count=3,
        )
        messages = comm["messages"]
        template_messages = comm["template_messages"]
        used_gemini = comm["used_gemini"]
        planner_reason = comm["planner_reason"]
        fallback_reason = comm["fallback_reason"]

        requires_approval = risk["risk_level"] in ("High", "Severe")
        pipeline_steps = [
            {
                "step": "Sense",
                "status": sensed["source"],
                "detail": (
                    f"Simulated scenario: {sensed['scenario']}"
                    if sensed["is_simulated"]
                    else f"Data source: {sensed['source']}"
                ),
            },
            {
                "step": "Risk (Rules)",
                "status": risk["risk_level"],
                "detail": f"Hazard: {risk['primary_hazard']} (water reports: {water_reports})",
            },
            {
                "step": "Planner",
                "status": "gemini" if used_gemini else "fallback",
                "detail": planner_reason or fallback_reason or "Selected 3 playbook actions.",
            },
            {
                "step": "Communicator",
                "status": "gemini" if used_gemini else "template",
                "detail": (
                    "EN/HI/MR intros generated by Gemini; action text verbatim from playbook.json."
                    if used_gemini
                    else f"Template fallback used ({fallback_reason or 'no Gemini output'})."
                ),
            },
            {
                "step": "Approval Gate",
                "status": (
                    "unavailable"
                    if sensed["source"] == "unavailable"
                    else ("pending_approval" if requires_approval else "auto_published")
                ),
                "detail": (
                    "No data — never shown as Low."
                    if sensed["source"] == "unavailable"
                    else (
                        "High/Severe held for coordinator approval; unverified citizen view uses templates only."
                        if requires_approval
                        else "Low/Moderate auto-published."
                    )
                ),
            },
        ]

        # Live fetch failed with NO cache: never store or show as "Low".
        if sensed["source"] == "unavailable":
            log_audit(
                conn=conn,
                actor="pipeline",
                action="data_unavailable",
                entity_type="location",
                entity_id=None,
                details={"location": location["id"]},
            )
            return _inactive_plan(location)

        if expires_at <= utc_now_iso():
            return _inactive_plan(location, "expired", simulated=bool(simulate_scenario))

        # Acquire a write lock before reading the latest version. Never hold it over
        # network I/O or inference. Simulation and live streams are independent.
        conn.execute("BEGIN IMMEDIATE")
        _expire_plans(conn)
        stream = (location["id"], int(sensed["is_simulated"]))
        previous = conn.execute(
            "SELECT * FROM plans WHERE location=? AND is_simulated=? ORDER BY id DESC LIMIT 1",
            stream,
        ).fetchone()
        if previous:
            previous_plan = _enrich_with_location(serialize_plan(previous))
            # Cached or equal observations must not undo a cancellation, a rejection
            # or an existing human decision. A new simulation is always intentional.
            older_live = (
                not simulate_scenario
                and previous["observed_at"]
                and (observed_at <= previous["observed_at"] or sensed["source"] == "cached")
            )
            same_evidence = (
                previous["risk_level"] == risk["risk_level"]
                and previous["primary_hazard"] == risk["primary_hazard"]
                and previous_plan["reasons"] == risk["reasons"]
            )
            if older_live and previous_plan["stale"]:
                return _inactive_plan(location, previous["status"], False, previous_plan)
            if older_live and (same_evidence or observed_at < previous["observed_at"]):
                if sensed["source"] == "cached":
                    previous_plan.update(
                        data_source="cached",
                        cached_at=sensed.get("cached_at"),
                        cache_age_minutes=sensed.get("cache_age_minutes"),
                    )
                    conn.execute(
                        "UPDATE plans SET data_source='cached' WHERE id=?", (previous["id"],)
                    )
                elif previous["data_source"] == "cached":
                    previous_plan["data_source"] = "live"
                    conn.execute(
                        "UPDATE plans SET data_source='live' WHERE id=?", (previous["id"],)
                    )
                return previous_plan

        if sensed["source"] in ("live", "simulated"):
            save_snapshot(
                conn=conn,
                location=location["id"],
                source=sensed["source"],
                is_simulated=sensed["is_simulated"],
                scenario=sensed["scenario"],
                raw_data=sensed["metrics"],
            )

        status = "pending_approval" if requires_approval else "published"
        published_at = None if requires_approval else now
        if previous and same_evidence and previous["status"] == "pending_approval":
            # Identical risk evidence retains its draft ID and exact reviewed action set.
            conn.execute(
                """UPDATE plans SET metrics_json=?, observed_at=?, expires_at=?, data_source=?
                   WHERE id=?""",
                (
                    json.dumps(sensed["metrics"]),
                    observed_at,
                    expires_at,
                    sensed["source"],
                    previous["id"],
                ),
            )
            log_audit(
                conn,
                "pipeline",
                "plan_pending_deduplicated",
                "plan",
                previous["id"],
                {"location": location["id"], "primary_hazard": risk["primary_hazard"]},
            )
            row = conn.execute("SELECT * FROM plans WHERE id=?", (previous["id"],)).fetchone()
            return _enrich_with_location(serialize_plan(row))

        # One active plan per city and stream. Never reveal an earlier warning when
        # the most recent alert is rejected, withdrawn or expires.
        conn.execute(
            """UPDATE plans SET status='superseded' WHERE location=? AND is_simulated=?
                       AND status IN ('pending_approval','published')""",
            stream,
        )

        cur = conn.execute(
            """
            INSERT INTO plans (
                location, risk_level, primary_hazard, is_demo_indicator,
                reasons_json, action_ids_json, role_action_ids_json, messages_json,
                template_messages_json, pipeline_steps_json, status,
                is_simulated, scenario, data_source, used_gemini,
                planner_reason, fallback_reason,
                reviewer_note, created_at, reviewed_at, published_at, metrics_json, observed_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                location["id"],
                risk["risk_level"],
                risk["primary_hazard"],
                int(risk["is_demo_indicator"]),
                json.dumps(risk["reasons"]),
                json.dumps(action_ids),
                json.dumps(role_action_ids),
                json.dumps(messages),
                json.dumps(template_messages),
                json.dumps(pipeline_steps),
                status,
                int(sensed["is_simulated"]),
                sensed["scenario"],
                sensed["source"],
                int(used_gemini),
                planner_reason,
                fallback_reason,
                None,
                now,
                None,
                published_at,
                json.dumps(sensed["metrics"]),
                observed_at,
                expires_at,
            ),
        )
        plan_id = int(cur.lastrowid)
        log_audit(
            conn=conn,
            actor="pipeline",
            action="plan_created",
            entity_type="plan",
            entity_id=plan_id,
            details={
                "location": location["id"],
                "risk_level": risk["risk_level"],
                "primary_hazard": risk["primary_hazard"],
                "status": status,
                "is_simulated": sensed["is_simulated"],
                "scenario": sensed["scenario"],
                "data_source": sensed["source"],
                "water_reports_count": water_reports,
            },
        )
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        out = _enrich_with_location(serialize_plan(row))
        out["cache_age_minutes"] = sensed.get("cache_age_minutes")
        out["cached_at"] = sensed.get("cached_at")
        return out


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "safestep",
        "environment": "vercel" if config.IS_VERCEL else "local",
        "database_persistence": config.DB_PERSISTENCE,
        "watch_mode": _watch_mode(),
    }


@app.get("/api/health/weather-check")
def health_weather_check() -> dict[str, Any]:
    """Read-only diagnostic showing live Open-Meteo connectivity from this server."""
    import httpx

    from backend.pipeline.sense import AIR_QUALITY_URL, FORECAST_URL, HTTP_HEADERS

    loc = get_location("mumbai") or load_locations()[0]
    out: dict[str, Any] = {}
    with httpx.Client(timeout=httpx.Timeout(6.0), headers=HTTP_HEADERS) as client:
        for key, url, params in (
            (
                "forecast",
                FORECAST_URL,
                {
                    "latitude": loc["lat"],
                    "longitude": loc["lon"],
                    "current": "temperature_2m",
                    "timezone": loc["timezone"],
                },
            ),
            (
                "air_quality",
                AIR_QUALITY_URL,
                {
                    "latitude": loc["lat"],
                    "longitude": loc["lon"],
                    "hourly": "pm2_5",
                    "forecast_days": 1,
                    "timezone": loc["timezone"],
                },
            ),
        ):
            try:
                r = client.get(url, params=params)
                out[key] = {"status": r.status_code, "ok": r.is_success}
            except Exception as exc:
                out[key] = {"status": None, "ok": False, "error": type(exc).__name__}
    return {"city": loc["id"], "checks": out}


@app.get("/")
def citizen_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/coordinator")
def coordinator_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "coordinator.html")


@app.get("/volunteer")
def volunteer_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "volunteer.html")


@app.get("/sw.js")
def service_worker() -> FileResponse:
    return FileResponse(
        FRONTEND_DIR / "sw.js",
        media_type="application/javascript",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache",
        },
    )


@app.get("/manifest.webmanifest")
def web_manifest() -> FileResponse:
    return FileResponse(
        FRONTEND_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/api/locations")
def api_locations() -> dict[str, Any]:
    return {"locations": load_locations()}


_india_weather_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_india_weather_lock = Lock()


@app.get("/api/india/regions")
def api_india_regions() -> dict[str, Any]:
    """Return all Indian states, union territories, and districts plus monitored cities."""
    regions = load_india_regions()
    return {
        "total_states_uts": len(regions),
        "total_districts": sum(r["district_count"] for r in regions),
        "regions": regions,
        "monitored_locations": load_locations(),
    }


@app.get("/api/india/weather")
def api_india_weather(
    name: str = Query(..., min_length=2, max_length=100),
    state: str = Query(default="", max_length=100),
    lat: float | None = Query(default=None, ge=6.0, le=37.6),
    lon: float | None = Query(default=None, ge=68.0, le=97.6),
) -> dict[str, Any]:
    """Fetch live Open-Meteo current weather for any Indian district/state without modifying monitored plans."""
    import httpx

    cache_key = f"{state.strip().lower()}|{name.strip().lower()}|{lat}|{lon}"
    now = monotonic()
    with _india_weather_lock:
        hit = _india_weather_cache.get(cache_key)
        if hit and now - hit[0] < 600:
            return {**hit[1], "cached": True}

    timeout = httpx.Timeout(min(8.0, config.OPEN_METEO_TIMEOUT_SECONDS))
    target_lat, target_lon, resolved_name = lat, lon, name.strip()
    try:
        with httpx.Client(timeout=timeout) as client:
            if target_lat is None or target_lon is None:
                # Try Open-Meteo geocoding scoped to India.
                geo_resp = client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={
                        "name": name.strip(),
                        "count": 10,
                        "language": "en",
                        "format": "json",
                        "countryCode": "IN",
                    },
                )
                geo_resp.raise_for_status()
                results = geo_resp.json().get("results") or []
                clean_state = state.lower().replace("(ut)", "").replace("(nct)", "").strip()
                match = None
                if clean_state:
                    match = next(
                        (
                            item
                            for item in results
                            if clean_state in (item.get("admin1") or "").lower()
                        ),
                        None,
                    )
                if match is None and results:
                    match = results[0]
                if not match:
                    raise HTTPException(
                        status_code=404,
                        detail=f"Coordinates not found for {name.strip()}.",
                    )
                target_lat = float(match["latitude"])
                target_lon = float(match["longitude"])
                resolved_name = match.get("name") or resolved_name

            fc_resp = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": target_lat,
                    "longitude": target_lon,
                    "current": (
                        "temperature_2m,apparent_temperature,precipitation,"
                        "weather_code,is_day,relative_humidity_2m,wind_speed_10m,"
                        "wind_gusts_10m,wind_direction_10m,cloud_cover"
                    ),
                    "timezone": "Asia/Kolkata",
                },
            )
            fc_resp.raise_for_status()
            fc = fc_resp.json()
            cur = fc.get("current") or {}
            payload = {
                "name": resolved_name,
                "state": state.strip(),
                "lat": round(target_lat, 4),
                "lon": round(target_lon, 4),
                "data_source": "Open-Meteo · District lookup",
                "cached": False,
                "observed_at": cur.get("time"),
                "metrics": {
                    "temperature_c": cur.get("temperature_2m"),
                    "apparent_temperature_c": cur.get("apparent_temperature"),
                    "precipitation_mm": cur.get("precipitation"),
                    "humidity_pct": cur.get("relative_humidity_2m"),
                    "wind_kmh": cur.get("wind_speed_10m"),
                    "wind_gust_kmh": cur.get("wind_gusts_10m"),
                    "wind_direction": cur.get("wind_direction_10m"),
                    "cloud_cover": cur.get("cloud_cover"),
                    "weather_code": cur.get("weather_code"),
                    "is_day": cur.get("is_day"),
                },
            }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Live weather lookup is currently unavailable for this district.",
        ) from exc

    with _india_weather_lock:
        if len(_india_weather_cache) > 250:
            _india_weather_cache.clear()
        _india_weather_cache[cache_key] = (now, payload)
    return payload


@app.get("/api/config")
def api_public_config() -> dict[str, str]:
    """Return safe, non-secret public client settings."""
    digits = "".join(ch for ch in DEMO_SMS_NUMBER if ch.isascii() and ch.isdigit())
    # This number is public. Never offer emergency short codes as a demo SMS recipient.
    return {"demo_sms_number": digits if 10 <= len(digits) <= 15 else ""}


@app.get("/api/playbook")
def api_playbook() -> dict[str, Any]:
    return load_playbook()


@app.get("/api/coordinator/auth-status")
def api_auth_status() -> dict[str, bool]:
    return {"pin_required": True, "configured": _pin_configured()}


def _refresh_live(location: str) -> dict[str, Any]:
    """Public reads refresh weather without repeated model calls for unchanged risks."""
    with _location_refresh_lock(location):
        with get_conn() as conn:
            prior = conn.execute(
                """SELECT risk_level, primary_hazard FROM plans
                   WHERE location=? AND is_simulated=0 ORDER BY id DESC LIMIT 1""",
                (location,),
            ).fetchone()
        return _execute_pipeline(
            location,
            gemini_only_on_change=True,
            prev_risk=prior["risk_level"] if prior else None,
            prev_hazard=prior["primary_hazard"] if prior else None,
        )


@app.get("/api/citizen/plan")
def api_citizen_plan(
    location: str = Query(..., min_length=1),
    lang: str = Query(default="en", pattern="^(en|hi|mr)$"),
    role: str = Query(default="resident", pattern="^(resident|commuter|farmer|elderly)$"),
    refresh: bool = Query(default=False),
    mode: str | None = Query(default=None, pattern="^(live|simulated)$"),
) -> dict[str, Any]:
    """Return the latest active plan for a citizen.

    - Live refresh (`refresh=true`) never overwrites or mixes with simulated plans.
    - If a High/Severe plan is still pending coordinator review, it is STILL returned
      with risk level, reasons, and playbook template actions labelled unverified.
    - If Open-Meteo fails with no live cache, returns 'Data unavailable', never 'Low'.
    """
    loc = get_location(location)
    if not loc:
        raise HTTPException(status_code=400, detail=f"Unknown location: {location}")

    if refresh and mode != "simulated":
        plan = _refresh_live(location)
    else:
        stream = None if mode is None else int(mode == "simulated")
        with get_conn() as conn:
            latest = conn.execute(
                """SELECT * FROM plans WHERE location=? AND (? IS NULL OR is_simulated=?)
                   ORDER BY id DESC LIMIT 1""",
                (location, stream, stream),
            ).fetchone()
        if latest:
            plan = _enrich_with_location(serialize_plan(latest))
            if plan["stale"]:
                status = plan["status"]
                if status in ("pending_approval", "published"):
                    status = "expired"
                plan = _inactive_plan(loc, status, plan["is_simulated"], plan)
            elif plan["data_source"] == "cached":
                plan["cached_at"] = plan["observed_at"]
                plan["cache_age_minutes"] = compute_cache_age_minutes(plan["observed_at"])
        elif mode == "simulated":
            plan = _inactive_plan(loc, simulated=True)
        else:
            plan = _refresh_live(location)

    is_unavailable = plan["risk_level"] == "Data unavailable"
    is_verified = plan["status"] == "published" and bool(plan["reviewed_at"]) and not is_unavailable

    # CRITICAL SAFETY RULE: Unverified citizen view uses ONLY template content,
    # NEVER Gemini-generated text, until a coordinator approves or edits.
    source_messages = plan["messages"] if is_verified else plan["template_messages"]
    localized = source_messages.get(lang, source_messages["en"])

    # Roles only filter approved playbook actions; they never change risk_level.
    # Use the exact role_action_ids snapshot covered by coordinator approval.
    approved_role_map = plan.get("role_action_ids") or {}
    locked_ids = approved_role_map.get(role)
    if locked_ids:
        role_actions_raw = resolve_actions(locked_ids)
    else:
        role_actions_raw = select_actions_for_role(
            primary_hazard=plan["primary_hazard"],
            role=role,
            preferred_ids=plan["action_ids"],
            count=3,
        )
    role_actions = [
        {
            "id": a["id"],
            "icon": a["icon"],
            "urgency": a["urgency"],
            "roles": a.get("roles", []),
            "text": a["text"][lang],
        }
        for a in role_actions_raw
    ]

    if is_unavailable:
        verification_label = plan["reasons"][0]
    elif is_verified:
        verification_label = "Coordinator approved"
    elif plan["status"] == "published":
        verification_label = "Automated assessment"
    else:
        verification_label = "Not yet verified by coordinator"

    return {
        "metrics": plan["metrics"],
        "observed_at": plan["observed_at"],
        "expires_at": plan["expires_at"],
        "stale": plan["stale"],
        "plan_id": plan["id"],
        "location": plan["location"],
        "location_name": plan["location_name"],
        "location_state": plan["location_state"],
        "risk_level": plan["risk_level"],
        "primary_hazard": plan["primary_hazard"],
        "is_demo_indicator": plan["is_demo_indicator"],
        "reasons": plan["reasons"],
        "action_ids": [a["id"] for a in role_actions],
        "lang": lang,
        "role": role,
        "headline": localized["headline"],
        "summary": localized["summary"],
        "actions": role_actions,
        "status": plan["status"],
        "verified": is_verified,
        "verification_label": verification_label,
        "is_simulated": plan["is_simulated"],
        "scenario": plan["scenario"],
        "data_source": plan["data_source"],
        "cache_age_minutes": plan.get("cache_age_minutes"),
        "cached_at": plan.get("cached_at"),
        "used_gemini": plan["used_gemini"] if is_verified else False,
        "reviewer_note": plan["reviewer_note"],
        "timestamp": plan["published_at"] or plan["created_at"],
        "created_at": plan["created_at"],
        "published_at": plan["published_at"],
    }


@app.post("/api/pipeline/run")
def api_pipeline_run(
    payload: PipelineRunRequest,
    _actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Run live or simulated analysis under coordinator control."""
    return _execute_pipeline(payload.location, simulate_scenario=payload.simulate_scenario)


@app.post("/api/help-requests", status_code=201)
def api_create_help_request(payload: HelpRequestCreate) -> dict[str, Any]:
    loc = get_location(payload.location)
    if not loc:
        raise HTTPException(status_code=400, detail=f"Unknown location: {payload.location}")

    now = utc_now_iso()
    reported_at = payload.reported_at.strip() if payload.reported_at else now
    reporter_name = (payload.reporter_name or "").strip()
    landmark = (payload.landmark or "").strip()
    contact = payload.contact.strip() if payload.contact else None
    notes = payload.notes.strip() if payload.notes else None

    with get_conn() as conn:
        # Serialize duplicate submissions before looking up the idempotency key.
        conn.execute("BEGIN IMMEDIATE")
        if payload.client_request_id:
            existing = conn.execute(
                "SELECT * FROM help_requests WHERE client_request_id = ?",
                (payload.client_request_id,),
            ).fetchone()
            if existing:
                # No personal data in a retry acknowledgement.
                return {
                    "id": existing["id"],
                    "status": existing["status"],
                    "client_request_id": payload.client_request_id,
                }

        cur = conn.execute(
            """
            INSERT INTO help_requests (
                location, reporter_name, contact, need_type, landmark, notes,
                status, latitude, longitude, gps_accuracy_m, reported_at,
                client_request_id, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.location,
                reporter_name,
                contact,
                payload.need_type,
                landmark,
                notes,
                payload.latitude,
                payload.longitude,
                payload.gps_accuracy_m,
                reported_at,
                payload.client_request_id or secrets.token_urlsafe(24),
                now,
                now,
            ),
        )
        req_id = int(cur.lastrowid)
        log_audit(
            conn=conn,
            actor="citizen",
            action="help_request_created",
            entity_type="help_request",
            entity_id=req_id,
            details={
                "location": payload.location,
                "need_type": payload.need_type,
                "has_gps": payload.latitude is not None and payload.longitude is not None,
            },
        )
        with _auto_assign_lock:
            auto_on = _auto_assign_enabled
        if auto_on:
            _auto_allocate_requests(conn, actor="auto_allocator", target_request_id=req_id)
        row = conn.execute("SELECT * FROM help_requests WHERE id = ?", (req_id,)).fetchone()
        return _enrich_with_location(serialize_help_request(row))


@app.patch("/api/help-requests/{request_id}/details")
def api_update_help_request_details(
    request_id: int,
    payload: HelpRequestDetailsUpdate,
) -> dict[str, Any]:
    """Attach optional follow-up info or async GPS coordinates after 1-tap send."""
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM help_requests WHERE id = ? AND client_request_id = ?",
            (request_id, payload.client_request_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Help request not found.")
        if row["status"] in ("resolved", "cancelled"):
            raise HTTPException(409, "This request has closed.")

        updates: dict[str, Any] = {}
        if payload.reporter_name is not None:
            updates["reporter_name"] = payload.reporter_name.strip()
        if payload.contact is not None:
            updates["contact"] = payload.contact.strip() or None
        if payload.landmark is not None:
            updates["landmark"] = payload.landmark.strip()
        if payload.notes is not None:
            updates["notes"] = payload.notes.strip() or None
        if payload.latitude is not None:
            updates["latitude"] = payload.latitude
        if payload.longitude is not None:
            updates["longitude"] = payload.longitude
        if payload.gps_accuracy_m is not None:
            updates["gps_accuracy_m"] = payload.gps_accuracy_m

        if updates:
            updates["updated_at"] = now
            conn.execute(
                """UPDATE help_requests
                   SET reporter_name=:reporter_name, contact=:contact, landmark=:landmark,
                       notes=:notes, latitude=:latitude, longitude=:longitude,
                       gps_accuracy_m=:gps_accuracy_m, updated_at=:updated_at
                   WHERE id=:id""",
                {**dict(row), **updates},
            )
            log_audit(
                conn=conn,
                actor="citizen",
                action="help_request_details_added",
                entity_type="help_request",
                entity_id=request_id,
                details={
                    "location": row["location"],
                    "fields": [k for k in updates if k != "updated_at"],
                },
            )

        updated = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        return _enrich_with_location(serialize_help_request(updated))


@app.get("/api/coordinator/overview")
def api_coordinator_overview(
    location: str | None = Query(default=None),
    _actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    if location and not get_location(location):
        raise HTTPException(status_code=400, detail=f"Unknown location: {location}")

    help_order = """
        ORDER BY
            CASE WHEN status IN ('open', 'new') THEN 0
                 WHEN status IN ('dispatched', 'assigned') THEN 1
                 ELSE 2 END,
            CASE WHEN need_type IN ('medical', 'rescue') THEN 0 ELSE 1 END,
            id DESC
    """

    with get_conn() as conn:
        _expire_timed_out_assignments(conn)
        _expire_plans(conn)
        active_rows = conn.execute(
            """SELECT * FROM plans WHERE status='published'
               AND (? IS NULL OR location=?) ORDER BY id DESC""",
            (location, location),
        ).fetchall()
        if location:
            pending_rows = conn.execute(
                "SELECT * FROM plans WHERE status = 'pending_approval' AND location = ? ORDER BY id DESC",
                (location,),
            ).fetchall()
            recent_rows = conn.execute(
                "SELECT * FROM plans WHERE status != 'pending_approval' AND location = ? ORDER BY id DESC LIMIT 20",
                (location,),
            ).fetchall()
            help_rows = conn.execute(
                f"SELECT * FROM help_requests WHERE location = ? {help_order} LIMIT 50",
                (location,),
            ).fetchall()
        else:
            pending_rows = conn.execute(
                "SELECT * FROM plans WHERE status = 'pending_approval' ORDER BY id DESC"
            ).fetchall()
            recent_rows = conn.execute(
                "SELECT * FROM plans WHERE status != 'pending_approval' ORDER BY id DESC LIMIT 20"
            ).fetchall()
            help_rows = conn.execute(
                f"SELECT * FROM help_requests {help_order} LIMIT 50"
            ).fetchall()

        resources = conn.execute(
            "SELECT * FROM practice_resources WHERE expires_at>? AND (? IS NULL OR location=?) ORDER BY id DESC",
            (utc_now_iso(), location, location),
        ).fetchall()
        audit_rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 60").fetchall()

        target_locs = [get_location(location)] if location else load_locations()
        location_summaries: list[dict[str, Any]] = []
        for loc in target_locs:
            if not loc:
                continue
            latest = conn.execute(
                """
                SELECT risk_level, primary_hazard, status, is_simulated, data_source,
                       published_at, created_at
                FROM plans
                WHERE location = ? AND status IN ('pending_approval', 'published')
                ORDER BY id DESC
                LIMIT 1
                """,
                (loc["id"],),
            ).fetchone()
            if latest:
                location_summaries.append(
                    {
                        "id": loc["id"],
                        "name": loc["name"],
                        "state": loc["state"],
                        "lat": loc["lat"],
                        "lon": loc["lon"],
                        "risk_level": latest["risk_level"],
                        "primary_hazard": latest["primary_hazard"],
                        "status": latest["status"],
                        "is_simulated": bool(latest["is_simulated"]),
                        "data_source": latest["data_source"],
                        "timestamp": latest["published_at"] or latest["created_at"],
                    }
                )
            else:
                location_summaries.append(
                    {
                        "id": loc["id"],
                        "name": loc["name"],
                        "state": loc["state"],
                        "lat": loc["lat"],
                        "lon": loc["lon"],
                        "risk_level": "No data",
                        "primary_hazard": None,
                        "status": "no_data",
                        "is_simulated": False,
                        "data_source": "none",
                        "timestamp": None,
                    }
                )

        busy_rows = conn.execute(
            """
            SELECT assigned_volunteer_id
            FROM help_requests
            WHERE assigned_volunteer_id IS NOT NULL
              AND status IN ('open', 'new', 'dispatched', 'assigned')
            """
        ).fetchall()
        busy_ids = {r["assigned_volunteer_id"] for r in busy_rows if r["assigned_volunteer_id"]}

        real_vol_rows = conn.execute("SELECT * FROM volunteers ORDER BY created_at DESC").fetchall()
        real_vols = [serialize_volunteer(r, include_token=True) for r in real_vol_rows]

        help_items = []
        for r in help_rows:
            item = _coordinator_receipt(r)
            if item["status"] in ("open", "new") and not item["assigned_volunteer_id"]:
                sv = suggest_volunteer(
                    location_id=item["location"],
                    location_name=item["location_name"],
                    need_type=item["need_type"],
                    busy_volunteer_ids=busy_ids,
                    real_volunteers=real_vols,
                )
                item["suggested_volunteer"] = sv
                waiting = datetime.now(UTC) - datetime.fromisoformat(item["created_at"])
                # Demo records are never a staffed response. A flag asks for
                # coordinator attention and does not contact external services.
                item["escalate"] = (
                    sv is None
                    or sv["is_demo"]
                    or waiting >= timedelta(minutes=3)
                    or item["volunteer_response"] in ("declined", "timed_out", "revoked")
                    or item["need_type"] in ("medical", "rescue")
                )
                avail_real = [
                    {
                        "id": v["id"],
                        "name": v["name"],
                        "skills": v["skills"],
                        "is_demo": False,
                    }
                    for v in real_vols
                    if v["location"] == item["location"]
                    and v["verified"]
                    and not v["revoked"]
                    and v["id"] not in busy_ids
                ]
                avail_demo = [
                    {
                        "id": v["id"],
                        "name": v["name"],
                        "skills": v["skills"],
                        "is_demo": True,
                    }
                    for v in load_volunteers()
                    if v["location"] == item["location"] and v["id"] not in busy_ids
                ]
                item["available_volunteers"] = [
                    v
                    for v in avail_real + avail_demo
                    if item["need_type"] not in ("medical", "rescue")
                    or item["need_type"] in v["skills"]
                ]
            else:
                item["suggested_volunteer"] = None
                item["escalate"] = item["status"] in ("assigned", "dispatched") and (
                    item["assigned_volunteer_id"] in get_volunteer_map()
                    or item["need_type"] in ("medical", "rescue")
                )
                item["available_volunteers"] = []
            help_items.append(item)

        # Keep unassigned requests needing escalation and urgent Medical/Trapped at the top.
        def _help_sort_key(it: dict[str, Any]) -> tuple[int, int, int, int]:
            st_rank = (
                0
                if it["status"] in ("open", "new")
                else (1 if it["status"] in ("dispatched", "assigned") else 2)
            )
            esc_rank = 0 if it.get("escalate") else 1
            urg_rank = 0 if it["need_type"] in ("medical", "rescue") else 1
            return (st_rank, esc_rank, urg_rank, -int(it["id"]))

        help_items.sort(key=_help_sort_key)

        demo_vols = []
        for v in load_volunteers():
            if location and v["location"] != location:
                continue
            v_status = "busy" if v["id"] in busy_ids else "available"
            item_v = _enrich_with_location(
                {
                    **v,
                    "is_demo": True,
                    "available": v_status == "available",
                    "status": v_status,
                }
            )
            demo_vols.append(item_v)

        real_vols_filtered = []
        for v in real_vols:
            if location and v["location"] != location:
                continue
            if v["revoked"]:
                v_status = "revoked"
            elif not v["verified"]:
                v_status = "pending"
            elif v["id"] in busy_ids:
                v_status = "busy"
            else:
                v_status = "available"
            item_v = _enrich_with_location(
                {
                    **v,
                    "is_demo": False,
                    "available": v_status == "available",
                    "status": v_status,
                }
            )
            real_vols_filtered.append(item_v)

        volunteers = real_vols_filtered + demo_vols
        pending_volunteers = [v for v in volunteers if v["status"] == "pending"]
        volunteer_counts = {
            "pending": sum(1 for v in volunteers if v["status"] == "pending"),
            "available": sum(1 for v in volunteers if v["status"] == "available"),
            "busy": sum(1 for v in volunteers if v["status"] == "busy"),
            "revoked": sum(1 for v in volunteers if v["status"] == "revoked"),
            "all": len(volunteers),
        }

        if location:
            watch_rows = conn.execute(
                "SELECT * FROM watch_events WHERE location = ? ORDER BY id DESC LIMIT 40",
                (location,),
            ).fetchall()
            report_rows = conn.execute(
                "SELECT * FROM community_reports WHERE location = ? ORDER BY id DESC LIMIT 50",
                (location,),
            ).fetchall()
            checkin_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM safe_checkins
                WHERE location = ? AND plan_id IN (
                    SELECT id FROM plans WHERE status IN ('pending_approval','published')
                )
                GROUP BY status
                """,
                (location,),
            ).fetchall()
        else:
            watch_rows = conn.execute(
                "SELECT * FROM watch_events ORDER BY id DESC LIMIT 40"
            ).fetchall()
            report_rows = conn.execute(
                "SELECT * FROM community_reports ORDER BY id DESC LIMIT 50"
            ).fetchall()
            checkin_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM safe_checkins
                WHERE plan_id IN (
                    SELECT id FROM plans WHERE status IN ('pending_approval','published')
                )
                GROUP BY status
                """
            ).fetchall()

        checkin_counts = {"safe": 0, "need_help": 0, "total": 0}
        for cr in checkin_rows:
            if cr["status"] in ("safe", "need_help"):
                checkin_counts[cr["status"]] = int(cr["cnt"])
        checkin_counts["total"] = checkin_counts["safe"] + checkin_counts["need_help"]

    return {
        "practice_resources": [dict(r) for r in resources],
        "system": {
            "database": f"Connected ({config.DB_PERSISTENCE})",
            "database_persistence": config.DB_PERSISTENCE,
            "watch_enabled": (
                not config.IS_VERCEL
                and os.getenv("WATCH_AGENT_ENABLED", "true").lower() != "false"
            ),
            "watch_mode": _watch_mode(),
            "gemini_configured": bool(config.GEMINI_API_KEY),
        },
        "active_plans": [_enrich_with_location(serialize_plan(r)) for r in active_rows],
        "filter_location": location,
        "location_summaries": location_summaries,
        "pending_volunteers": pending_volunteers,
        "volunteer_counts": volunteer_counts,
        "volunteers": volunteers,
        "community_reports": [
            _enrich_with_location(serialize_community_report(r)) for r in report_rows
        ],
        "checkin_counts": checkin_counts,
        "watch_status": get_watch_status(),
        "watch_interval_minutes": config.WATCH_INTERVAL_SECONDS // 60,
        "watch_events": [serialize_watch_event(r) for r in watch_rows],
        "pending_plans": [_enrich_with_location(serialize_plan(r)) for r in pending_rows],
        "recent_plans": [_enrich_with_location(serialize_plan(r)) for r in recent_rows],
        "help_requests": help_items,
        "audit_log": [serialize_audit(r) for r in audit_rows],
    }


@app.get("/api/watch/status")
def public_watch_status() -> dict[str, Any]:
    """Scheduler health only. No events, contacts, alert content or secrets."""
    status = get_watch_status()
    if not status["enabled"]:
        status["next_check_at"] = None
    status["mode"] = _watch_mode()
    return status


def _require_cron_or_coordinator(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_coordinator_pin: str | None = Header(default=None, alias="X-Coordinator-Pin"),
) -> str:
    """Protect scheduled Watch Agent runs with CRON_SECRET Bearer token or Coordinator PIN."""
    cron_secret = (os.getenv("CRON_SECRET", "") or config.CRON_SECRET).strip()
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        if not cron_secret:
            raise HTTPException(
                status_code=503, detail="CRON_SECRET is not configured for scheduled monitoring."
            )
        if not secrets.compare_digest(cron_secret.encode(), token.encode()):
            raise HTTPException(status_code=401, detail="Invalid cron authorization token.")
        return "cron"
    if x_coordinator_pin:
        return require_coordinator(request, x_coordinator_pin)
    if not cron_secret and not _pin_configured():
        raise HTTPException(
            status_code=503, detail="Configure CRON_SECRET or COORDINATOR_PIN to run monitoring."
        )
    raise HTTPException(status_code=401, detail="Authorization required for scheduled watch run.")


@app.api_route("/api/cron/watch", methods=["GET", "POST"])
def api_cron_watch(
    actor: str = Depends(_require_cron_or_coordinator),
) -> dict[str, Any]:
    """Protected scheduled monitoring entrypoint for Vercel Cron / external schedulers."""
    try:
        events = run_watch_cycle(_execute_pipeline, trigger=actor)
    except WatchBusy as exc:
        raise HTTPException(status_code=409, detail="Watch cycle already running.") from exc
    return {"checked": len(events), "trigger": actor, "status": get_watch_status()}


@app.post("/api/coordinator/watch/run")
def api_run_watch_now(
    _actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Manually trigger the Watch Agent across all configured locations."""
    try:
        events = run_watch_cycle(_execute_pipeline, trigger="manual")
    except WatchBusy as exc:
        raise HTTPException(409, "A check is already running.") from exc
    return {"checked": len(events), "events": events}


@app.post("/api/coordinator/plans/{plan_id}/cancel")
def cancel_plan(plan_id: int, actor: str = Depends(require_coordinator)) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _expire_plans(conn)
        row = conn.execute("SELECT * FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Plan not found.")
        if row["status"] not in ("pending_approval", "published"):
            raise HTTPException(409, "This plan is no longer active.")
        conn.execute("UPDATE plans SET status='cancelled' WHERE id=?", (plan_id,))
        log_audit(conn, actor, "plan_cancelled", "plan", plan_id, {"location": row["location"]})
        return {"id": plan_id, "status": "cancelled"}


@app.post("/api/coordinator/plans/{plan_id}/decision")
def api_coordinator_decision(
    plan_id: int,
    payload: CoordinatorDecisionRequest,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _expire_plans(conn)
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Plan not found.")
        if row["status"] != "pending_approval":
            raise HTTPException(
                status_code=409,
                detail=f"Plan is already '{row['status']}' and cannot be decided again.",
            )

        note = payload.note.strip() if payload.note else None
        action_ids = json.loads(row["action_ids_json"])
        raw_role_ids = row["role_action_ids_json"]
        role_action_ids = (
            json.loads(raw_role_ids)
            if raw_role_ids
            else build_role_action_ids(row["primary_hazard"], preferred_ids=action_ids, count=3)
        )
        messages = json.loads(row["messages_json"])
        new_status = "published"
        published_at: str | None = now

        if payload.decision == "edit":
            if not payload.action_ids:
                raise HTTPException(
                    status_code=400,
                    detail="Editing requires exactly 3 valid playbook action_ids.",
                )
            try:
                action_ids = validate_action_ids(payload.action_ids)
                allowed = {a["id"] for a in get_allowed_actions(row["primary_hazard"])}
                if not set(action_ids).issubset(allowed):
                    raise ValueError("Actions must belong to this hazard.")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            role_action_ids = build_role_action_ids(
                row["primary_hazard"], preferred_ids=action_ids, count=3
            )
            loc = get_location(row["location"])
            loc_name = loc["name"] if loc else row["location"]
            messages = build_template_messages(
                location_name=loc_name,
                risk_level=row["risk_level"],
                primary_hazard=row["primary_hazard"],
                reasons=json.loads(row["reasons_json"]),
                action_ids=action_ids,
            )
            audit_action = "plan_edited_and_published"
        elif payload.decision == "approve":
            audit_action = "plan_approved_and_published"
        else:
            new_status = "rejected"
            published_at = None
            audit_action = "plan_rejected"

        conn.execute(
            """
            UPDATE plans
            SET status = ?, action_ids_json = ?, role_action_ids_json = ?, messages_json = ?,
                reviewer_note = ?, reviewed_at = ?, published_at = ?
            WHERE id = ?
            """,
            (
                new_status,
                json.dumps(action_ids),
                json.dumps(role_action_ids),
                json.dumps(messages),
                note,
                now,
                published_at,
                plan_id,
            ),
        )
        log_audit(
            conn=conn,
            actor=actor,
            action=audit_action,
            entity_type="plan",
            entity_id=plan_id,
            details={
                "location": row["location"],
                "decision": payload.decision,
                "action_ids": action_ids,
                "role_action_ids": role_action_ids,
                "note": note,
            },
        )
        updated = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
        return _enrich_with_location(serialize_plan(updated))


@app.post("/api/help-requests/{client_request_id}/cancel")
def cancel_help_request(client_request_id: str) -> dict[str, Any]:
    """Cancel a local request using its opaque citizen receipt."""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, status FROM help_requests WHERE client_request_id=?", (client_request_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Help request not found.")
        if row["status"] == "resolved":
            raise HTTPException(409, "This request is already resolved.")
        if row["status"] != "cancelled":
            conn.execute(
                """UPDATE help_requests
                   SET status='cancelled', assigned_volunteer_id=NULL, assigned_volunteer_name=NULL,
                       assigned_at=NULL, assignment_expires_at=NULL, volunteer_response=NULL,
                       volunteer_responded_at=NULL, reporter_name='', contact=NULL,
                       notes=NULL, landmark='', latitude=NULL, longitude=NULL,
                       gps_accuracy_m=NULL, updated_at=? WHERE id=?""",
                (utc_now_iso(), row["id"]),
            )
            log_audit(conn, "citizen", "help_request_cancelled", "help_request", row["id"], {})
        return {
            "id": row["id"],
            "status": "cancelled",
            "status_label": "Cancelled",
            "accepted": False,
        }


@app.get("/api/help-requests/{client_request_id}/status")
def api_citizen_help_status(client_request_id: str) -> dict[str, Any]:
    """Return ONLY non-personal status for a citizen's own help request.

    Assigned only means offered. Accepted requires a volunteer response.
    Never 'Help is coming', and never any volunteer personal details.
    """
    with get_conn() as conn:
        _expire_timed_out_assignments(conn)
        row = conn.execute(
            "SELECT status, assigned_volunteer_id, volunteer_response FROM help_requests WHERE client_request_id = ?",
            (client_request_id,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Help request not found.")

    raw = row["status"]
    vresp = row["volunteer_response"]
    if raw in ("resolved", "cancelled"):
        label = raw.capitalize()
        accepted = False
    elif raw in ("assigned", "dispatched") and row["assigned_volunteer_id"] and vresp == "accepted":
        label = "Accepted"
        accepted = True
    elif raw in ("assigned", "dispatched") and row["assigned_volunteer_id"]:
        label = "Assigned"
        accepted = False
    else:
        label = "Sent"
        accepted = False

    return {
        "client_request_id": client_request_id,
        "status_label": label,
        "accepted": accepted,
    }


@app.post("/api/reports", status_code=201)
def api_create_community_report(payload: CommunityReportCreate) -> dict[str, Any]:
    """One-tap community hazard report (starts as Unverified; rate-limited per device)."""
    loc = get_location(payload.location)
    if not loc:
        raise HTTPException(status_code=400, detail=f"Unknown location: {payload.location}")

    now_dt = datetime.now(UTC).replace(microsecond=0)
    now = now_dt.isoformat().replace("+00:00", "Z")
    cutoff = (now_dt - timedelta(minutes=10)).isoformat().replace("+00:00", "Z")

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if payload.client_report_id:
            existing = conn.execute(
                "SELECT * FROM community_reports WHERE client_report_id = ?",
                (payload.client_report_id,),
            ).fetchone()
            if existing:
                return _enrich_with_location(serialize_community_report(existing))

        recent_dup = conn.execute(
            """
            SELECT id FROM community_reports
            WHERE device_id = ? AND location = ? AND report_type = ? AND is_simulated = ?
              AND created_at >= ?
            LIMIT 1
            """,
            (
                payload.device_id,
                payload.location,
                payload.report_type,
                int(payload.is_simulated),
                cutoff,
            ),
        ).fetchone()
        if recent_dup:
            raise HTTPException(
                status_code=429,
                detail="You already submitted this report recently. Please wait 10 minutes before repeating.",
            )

        cur = conn.execute(
            """
            INSERT INTO community_reports (location, report_type, device_id, client_report_id, status, created_at, is_simulated)
            VALUES (?, ?, ?, ?, 'unverified', ?, ?)
            """,
            (
                payload.location,
                payload.report_type,
                payload.device_id,
                payload.client_report_id,
                now,
                int(payload.is_simulated),
            ),
        )
        rep_id = int(cur.lastrowid)
        log_audit(
            conn=conn,
            actor="citizen",
            action="community_report_created",
            entity_type="community_report",
            entity_id=rep_id,
            details={"location": payload.location, "report_type": payload.report_type},
        )
        row = conn.execute("SELECT * FROM community_reports WHERE id = ?", (rep_id,)).fetchone()
        return _enrich_with_location(serialize_community_report(row))


@app.get("/api/citizen/reports")
def api_citizen_verified_reports(
    is_simulated: bool = False,
    location: str = Query(..., min_length=1),
) -> dict[str, Any]:
    """Return ONLY coordinator-verified community reports for the citizen page."""
    if not get_location(location):
        raise HTTPException(status_code=400, detail=f"Unknown location: {location}")

    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM community_reports
            WHERE location = ? AND is_simulated = ? AND status = 'verified'
              AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 day')
            ORDER BY id DESC
            LIMIT 20
            """,
            (location, int(is_simulated)),
        ).fetchall()
    return {
        "location": location,
        "reports": [serialize_community_report(r) for r in rows],
    }


@app.post("/api/coordinator/reports/{report_id}/decision")
def api_coordinator_report_decision(
    report_id: int,
    payload: CommunityReportDecisionRequest,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Coordinator verifies or dismisses a community report."""
    now = utc_now_iso()
    new_status = "verified" if payload.decision == "verify" else "dismissed"
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM community_reports WHERE id = ?", (report_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Report not found.")
        conn.execute(
            "UPDATE community_reports SET status = ?, reviewed_at = ? WHERE id = ?",
            (new_status, now, report_id),
        )
        log_audit(
            conn=conn,
            actor=actor,
            action=f"community_report_{new_status}",
            entity_type="community_report",
            entity_id=report_id,
            details={"location": row["location"], "report_type": row["report_type"]},
        )
        updated = conn.execute(
            "SELECT * FROM community_reports WHERE id = ?", (report_id,)
        ).fetchone()
        return _enrich_with_location(serialize_community_report(updated))


@app.post("/api/checkins", status_code=200)
def api_safe_checkin(payload: SafeCheckinRequest) -> dict[str, Any]:
    """Record or update one Safe Check-In response per device per plan."""
    if not get_location(payload.location):
        raise HTTPException(status_code=400, detail=f"Unknown location: {payload.location}")

    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _expire_plans(conn)
        plan_row = conn.execute("SELECT * FROM plans WHERE id = ?", (payload.plan_id,)).fetchone()
        if not plan_row:
            raise HTTPException(status_code=404, detail="Plan not found.")

        if plan_row["location"] != payload.location:
            raise HTTPException(400, "Check-in location does not match the plan.")
        if plan_row["status"] not in ("pending_approval", "published") or plan_row[
            "risk_level"
        ] not in ("High", "Severe"):
            raise HTTPException(409, "Check-in no longer active for this plan.")
        existing = conn.execute(
            "SELECT id, status FROM safe_checkins WHERE plan_id = ? AND device_id = ?",
            (payload.plan_id, payload.device_id),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE safe_checkins SET status = ?, updated_at = ? WHERE id = ?",
                (payload.status, now, existing["id"]),
            )
            action = "safe_checkin_updated"
            entity_id = int(existing["id"])
        else:
            cur = conn.execute(
                """
                INSERT INTO safe_checkins (plan_id, location, device_id, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (payload.plan_id, payload.location, payload.device_id, payload.status, now, now),
            )
            action = "safe_checkin_recorded"
            entity_id = int(cur.lastrowid)

        log_audit(
            conn=conn,
            actor="citizen",
            action=action,
            entity_type="safe_checkin",
            entity_id=entity_id,
            details={
                "plan_id": payload.plan_id,
                "location": payload.location,
                "status": payload.status,
            },
        )
        return {
            "id": entity_id,
            "plan_id": payload.plan_id,
            "location": payload.location,
            "status": payload.status,
            "updated_at": now,
        }


@app.post("/api/volunteers/register", status_code=201)
def api_register_volunteer(payload: VolunteerRegisterRequest) -> dict[str, Any]:
    """Register a volunteer for real-device dispatch. Inactive until coordinator verifies."""
    loc = get_location(payload.location)
    if not loc:
        raise HTTPException(status_code=400, detail=f"Unknown location: {payload.location}")
    if not payload.name.strip() or not payload.phone.strip():
        raise HTTPException(400, "A name and test phone number are required.")
    if not payload.consent:
        raise HTTPException(
            status_code=400, detail="Consent is required to register as a volunteer."
        )

    vol_id = f"vol_real_{secrets.token_hex(6)}"
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO volunteers (
                id, name, phone, location, skills_json, consent,
                verified, revoked, access_token, created_at
            )
            VALUES (?, ?, ?, ?, ?, 1, 0, 0, NULL, ?)
            """,
            (
                vol_id,
                payload.name.strip(),
                payload.phone.strip(),
                payload.location,
                json.dumps(list(dict.fromkeys(payload.skills))),
                now,
            ),
        )
        log_audit(
            conn=conn,
            actor="volunteer",
            action="volunteer_registered",
            entity_type="volunteer",
            entity_id=None,
            details={
                "volunteer_id": vol_id,
                "location": payload.location,
                "skills": payload.skills,
            },
        )
        row = conn.execute("SELECT * FROM volunteers WHERE id = ?", (vol_id,)).fetchone()
        return serialize_volunteer(row, include_token=False)


@app.post("/api/coordinator/volunteers/{volunteer_id}/verify")
def api_verify_volunteer(
    volunteer_id: str,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Coordinator verifies a volunteer and generates a private, revocable access link."""
    now = utc_now_iso()
    token = secrets.token_urlsafe(24)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Volunteer not found.")
        conn.execute(
            """
            UPDATE volunteers
            SET verified = 1, revoked = 0, access_token = ?, verified_at = ?, revoked_at = NULL
            WHERE id = ?
            """,
            (token, now, volunteer_id),
        )
        log_audit(
            conn=conn,
            actor=actor,
            action="volunteer_verified",
            entity_type="volunteer",
            entity_id=None,
            details={"volunteer_id": volunteer_id, "location": row["location"]},
        )
        updated = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        return serialize_volunteer(updated, include_token=True)


@app.post("/api/coordinator/volunteers/{volunteer_id}/reject")
def api_reject_volunteer(
    volunteer_id: str,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Coordinator rejects a pending volunteer registration so they cannot be assigned."""
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Volunteer not found.")
        conn.execute(
            """
            UPDATE volunteers
            SET verified = 0, revoked = 1, access_token = NULL, revoked_at = ?
            WHERE id = ?
            """,
            (now, volunteer_id),
        )
        _release_volunteer(conn, volunteer_id)
        log_audit(
            conn=conn,
            actor=actor,
            action="volunteer_rejected",
            entity_type="volunteer",
            entity_id=None,
            details={"volunteer_id": volunteer_id, "location": row["location"]},
        )
        updated = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        return serialize_volunteer(updated, include_token=False)


@app.post("/api/coordinator/volunteers/{volunteer_id}/revoke")
def api_revoke_volunteer(
    volunteer_id: str,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Coordinator revokes a volunteer's private access link."""
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Volunteer not found.")
        conn.execute(
            """
            UPDATE volunteers
            SET revoked = 1, access_token = NULL, revoked_at = ?
            WHERE id = ?
            """,
            (now, volunteer_id),
        )
        _release_volunteer(conn, volunteer_id)
        log_audit(
            conn=conn,
            actor=actor,
            action="volunteer_revoked",
            entity_type="volunteer",
            entity_id=None,
            details={"volunteer_id": volunteer_id, "location": row["location"]},
        )
        updated = conn.execute("SELECT * FROM volunteers WHERE id = ?", (volunteer_id,)).fetchone()
        return serialize_volunteer(updated, include_token=False)


def _release_volunteer(conn, volunteer_id: str) -> None:
    """Remove access to active tasks and return cases for immediate review."""
    conn.execute(
        """UPDATE help_requests SET status='new', assigned_volunteer_id=NULL,
           assigned_volunteer_name=NULL, assigned_at=NULL, assignment_expires_at=NULL,
           volunteer_response='revoked', volunteer_responded_at=NULL, updated_at=?
           WHERE assigned_volunteer_id=? AND status IN ('assigned','dispatched')""",
        (utc_now_iso(), volunteer_id),
    )


def _coordinator_receipt(row) -> dict[str, Any]:
    item = _enrich_with_location(serialize_help_request(row))
    item.pop("client_request_id", None)
    return item


def _volunteer_task(row) -> dict[str, Any]:
    """Expose contact and location only for the duration of an accepted task."""
    item = _coordinator_receipt(row)
    if item["volunteer_response"] != "accepted" or item["status"] not in ("assigned", "dispatched"):
        for field in (
            "contact",
            "latitude",
            "longitude",
            "gps_accuracy_m",
            "reporter_name",
            "notes",
            "landmark",
        ):
            item[field] = None
    return item


@app.get("/api/volunteer/tasks")
def api_volunteer_tasks(
    volunteer: Annotated[dict[str, Any], Depends(require_volunteer)],
) -> dict[str, Any]:
    """Return ONLY active tasks assigned to this verified, non-revoked volunteer.

    Citizen phone and GPS coordinates are hidden until the volunteer clicks Accept.
    """
    with get_conn() as conn:
        _expire_timed_out_assignments(conn)
        rows = conn.execute(
            """
            SELECT * FROM help_requests
            WHERE assigned_volunteer_id = ?
              AND status IN ('assigned', 'dispatched')
            ORDER BY id DESC
            """,
            (volunteer["id"],),
        ).fetchall()

    tasks = [_volunteer_task(r) for r in rows]
    return {
        "volunteer": {
            "id": volunteer["id"],
            "name": volunteer["name"],
            "location": volunteer["location"],
            "skills": volunteer["skills"],
        },
        "tasks": tasks,
    }


@app.post("/api/volunteer/tasks/{request_id}/respond")
def api_volunteer_respond(
    request_id: int,
    payload: VolunteerTaskRespondRequest,
    volunteer: Annotated[dict[str, Any], Depends(require_volunteer)],
) -> dict[str, Any]:
    """Volunteer accepts, declines, or resolves ONLY a task assigned to them."""
    now = utc_now_iso()
    with get_conn() as conn:
        _expire_timed_out_assignments(conn)
        row = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Help request not found.")
        if row["assigned_volunteer_id"] != volunteer["id"]:
            raise HTTPException(status_code=403, detail="This task is not assigned to you.")

        if row["status"] not in ("assigned", "dispatched"):
            raise HTTPException(409, "Task is no longer assigned.")
        if payload.action == "resolve" and row["volunteer_response"] != "accepted":
            raise HTTPException(409, "Accept the task before marking it resolved.")
        if payload.action == "accept":
            conn.execute(
                """
                UPDATE help_requests
                SET volunteer_response = 'accepted', assignment_expires_at=NULL, volunteer_responded_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (now, now, request_id),
            )
            audit_action = "volunteer_accepted"
        elif payload.action == "decline":
            conn.execute(
                """
                UPDATE help_requests
                SET status = 'new',
                    assigned_volunteer_id = NULL,
                    assigned_volunteer_name = NULL,
                    assigned_at = NULL,
                    assignment_expires_at = NULL,
                    volunteer_response = 'declined',
                    volunteer_responded_at = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (now, now, request_id),
            )
            audit_action = "volunteer_declined"
        else:
            conn.execute(
                """
                UPDATE help_requests
                SET status = 'resolved',
                    volunteer_response = 'accepted',
                    volunteer_responded_at = COALESCE(volunteer_responded_at, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (now, now, request_id),
            )
            audit_action = "volunteer_resolved"

        log_audit(
            conn=conn,
            actor=f"volunteer:{volunteer['id']}",
            action=audit_action,
            entity_type="help_request",
            entity_id=request_id,
            details={"location": row["location"]},
        )
        updated = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        return _volunteer_task(updated)


@app.post("/api/coordinator/help-requests/{request_id}/assign")
def api_assign_volunteer(
    request_id: int,
    payload: VolunteerAssignRequest,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """Coordinator explicitly confirms assigning a verified real or demo volunteer."""
    now_dt = datetime.now(UTC).replace(microsecond=0)
    now = now_dt.isoformat().replace("+00:00", "Z")
    expires_at = (now_dt + timedelta(minutes=3)).isoformat().replace("+00:00", "Z")

    with get_conn() as conn:
        _expire_timed_out_assignments(conn)
        row = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Help request not found.")

        if row["status"] not in ("open", "new"):
            raise HTTPException(409, "Only unassigned, open requests may be assigned.")
        real_row = conn.execute(
            "SELECT * FROM volunteers WHERE id = ?", (payload.volunteer_id,)
        ).fetchone()
        if real_row:
            if not real_row["verified"] or real_row["revoked"]:
                raise HTTPException(
                    status_code=400, detail="Volunteer is not verified or is revoked."
                )
            vol = serialize_volunteer(real_row, include_token=False)
            is_demo = False
        else:
            demo_vol = get_volunteer_map().get(payload.volunteer_id)
            if not demo_vol:
                raise HTTPException(status_code=404, detail="Volunteer not found.")
            vol = demo_vol
            is_demo = True

        if row["need_type"] in ("medical", "rescue") and row["need_type"] not in vol["skills"]:
            raise HTTPException(400, "The selected volunteer lacks the required skill.")
        if vol["location"] != row["location"]:
            raise HTTPException(
                status_code=400,
                detail="Selected volunteer belongs to a different location.",
            )

        busy = conn.execute(
            """
            SELECT id FROM help_requests
            WHERE assigned_volunteer_id = ?
              AND status IN ('open', 'new', 'dispatched', 'assigned')
              AND id != ?
            """,
            (vol["id"], request_id),
        ).fetchone()
        if busy:
            raise HTTPException(
                status_code=409,
                detail=f"{vol['name']} is currently assigned to help request #{busy['id']}.",
            )

        conn.execute(
            """
            UPDATE help_requests
            SET status = 'assigned', assigned_volunteer_id = ?,
                assigned_volunteer_name = ?, assigned_at = ?,
                assignment_expires_at = ?, volunteer_response = 'pending',
                volunteer_responded_at = NULL, updated_at = ?
            WHERE id = ?
            """,
            (vol["id"], vol["name"], now, expires_at, now, request_id),
        )
        log_audit(
            conn=conn,
            actor=actor,
            action="volunteer_assigned",
            entity_type="help_request",
            entity_id=request_id,
            details={
                "location": row["location"],
                "volunteer_id": vol["id"],
                "is_demo": is_demo,
                "expires_at": expires_at,
                "has_note": bool(payload.note),
            },
        )
        updated = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        return _coordinator_receipt(updated)


@app.patch("/api/coordinator/help-requests/{request_id}")
def api_update_help_request(
    request_id: int,
    payload: HelpRequestUpdate,
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    now = utc_now_iso()
    status_norm = {
        "open": "new",
        "new": "new",
        "dispatched": "assigned",
        "assigned": "assigned",
        "resolved": "resolved",
    }[payload.status]
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Help request not found.")
        if row["status"] in ("cancelled", "resolved"):
            raise HTTPException(409, "This request has closed.")
        if status_norm == "assigned" and not row["assigned_volunteer_id"]:
            raise HTTPException(409, "Use the assignment action to select a volunteer first.")
        if status_norm == "new":
            conn.execute(
                """UPDATE help_requests SET assigned_volunteer_id=NULL,
                   assigned_volunteer_name=NULL, assigned_at=NULL, assignment_expires_at=NULL,
                   volunteer_response=NULL, volunteer_responded_at=NULL WHERE id=?""",
                (request_id,),
            )
        conn.execute(
            "UPDATE help_requests SET status = ?, updated_at = ? WHERE id = ?",
            (status_norm, now, request_id),
        )
        log_audit(
            conn=conn,
            actor=actor,
            action="help_request_updated",
            entity_type="help_request",
            entity_id=request_id,
            details={
                "location": row["location"],
                "old_status": row["status"],
                "new_status": status_norm,
            },
        )
        updated = conn.execute("SELECT * FROM help_requests WHERE id = ?", (request_id,)).fetchone()
        return _coordinator_receipt(updated)


@app.get("/api/citizen/practice-resources")
def practice_resources(location: str):
    """Examples for training exercises only. No navigation, coordinates or promises of capacity."""
    if not get_location(location):
        raise HTTPException(400, "Unknown location.")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM practice_resources WHERE location=? AND expires_at>? ORDER BY id DESC",
            (location, utc_now_iso()),
        ).fetchall()
    return {"is_simulated": True, "resources": [dict(r) for r in rows]}


@app.post("/api/coordinator/practice-resources", status_code=201)
def create_resource(payload: PracticeResource, actor: str = Depends(require_coordinator)):
    if (
        not get_location(payload.location)
        or not payload.name.strip()
        or not payload.description.strip()
    ):
        raise HTTPException(400, "Check the selected city, name and description.")
    created = datetime.now(UTC).replace(microsecond=0)
    until = (created + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    with get_conn() as conn:
        ref = conn.execute(
            "INSERT INTO practice_resources(location, kind, name, description, created_at, expires_at) VALUES(?,?,?,?,?,?)",
            (
                payload.location,
                payload.kind,
                payload.name.strip(),
                payload.description.strip(),
                utc_now_iso(),
                until,
            ),
        ).lastrowid
        log_audit(
            conn, actor, "practice_resource_added", "resource", ref, {"location": payload.location}
        )
    return {"id": ref, "expires_at": until, "is_simulated": True}


@app.post("/api/coordinator/practice-resources/{resource_id}/withdraw")
def withdraw_resource(resource_id: int, actor: str = Depends(require_coordinator)):
    with get_conn() as conn:
        result = conn.execute("DELETE FROM practice_resources WHERE id=?", (resource_id,))
        if not result.rowcount:
            raise HTTPException(404, "Resource already withdrawn.")
        log_audit(conn, actor, "practice_resource_removed", "resource", resource_id, {})
    return {"id": resource_id, "withdrawn": True}


@app.post("/api/coordinator/broadcast", status_code=201)
def api_create_emergency_broadcast(
    payload: dict[str, Any], _actor: str = Depends(require_coordinator)
) -> dict[str, Any]:
    """Send a local location-based emergency alert to citizens in a city (or all cities)."""
    location = str(payload.get("location") or "").strip().lower()
    if location != "all" and not get_location(location):
        raise HTTPException(status_code=400, detail="Select a valid monitored city or 'all'.")
    severity = str(payload.get("severity") or "Severe").strip().title()
    if severity not in ("High", "Severe"):
        raise HTTPException(status_code=400, detail="Severity must be High or Severe.")
    title = str(payload.get("title") or "").strip()[:140]
    message = str(payload.get("message") or "").strip()[:500]
    if not title or not message:
        raise HTTPException(status_code=400, detail="Alert title and message are required.")

    now = utc_now_iso()
    expires_at = (
        (datetime.now(UTC) + timedelta(hours=1))
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO emergency_broadcasts (location, severity, title, message, status, created_at, expires_at)
               VALUES (?, ?, ?, ?, 'active', ?, ?)""",
            (location, severity, title, message, now, expires_at),
        )
        bid = int(cur.lastrowid)
        log_audit(
            conn,
            "coordinator",
            "emergency_broadcast_sent",
            "broadcast",
            bid,
            {"location": location, "severity": severity, "title": title},
        )
        row = conn.execute("SELECT * FROM emergency_broadcasts WHERE id=?", (bid,)).fetchone()
    return dict(row)


@app.get("/api/citizen/broadcasts")
def api_citizen_broadcasts(
    location: str = Query(default="", max_length=60),
) -> dict[str, Any]:
    """Return active location-based emergency broadcasts for the selected city (or 'all')."""
    loc = location.strip().lower()
    now = utc_now_iso()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, location, severity, title, message, created_at, expires_at
               FROM emergency_broadcasts
               WHERE status='active' AND expires_at > ?
                 AND (location='all' OR location=?)
               ORDER BY id DESC LIMIT 10""",
            (now, loc),
        ).fetchall()
    return {"broadcasts": [dict(r) for r in rows]}


@app.get("/api/coordinator/broadcasts")
def api_coordinator_broadcasts(
    _actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM emergency_broadcasts
               WHERE status='active' AND expires_at > ?
               ORDER BY id DESC LIMIT 20""",
            (now,),
        ).fetchall()
    return {"broadcasts": [dict(r) for r in rows]}


@app.post("/api/coordinator/broadcasts/{broadcast_id}/cancel")
def api_cancel_emergency_broadcast(
    broadcast_id: int, _actor: str = Depends(require_coordinator)
) -> dict[str, str]:
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE emergency_broadcasts SET status='cancelled' WHERE id=? AND status='active'",
            (broadcast_id,),
        )
        if not cur.rowcount:
            raise HTTPException(status_code=404, detail="Active broadcast not found.")
        log_audit(conn, "coordinator", "emergency_broadcast_cancelled", "broadcast", broadcast_id, {})
    return {"status": "cancelled"}


def _auto_allocate_requests(
    conn, actor: str = "coordinator", target_request_id: int | None = None
) -> dict[str, Any]:
    """Automatically allocate open unassigned help requests to the best nearby free volunteer."""
    _expire_timed_out_assignments(conn)
    now_dt = datetime.now(UTC).replace(microsecond=0)
    now = now_dt.isoformat().replace("+00:00", "Z")
    expires_at = (now_dt + timedelta(minutes=3)).isoformat().replace("+00:00", "Z")

    busy_rows = conn.execute(
        """SELECT DISTINCT assigned_volunteer_id FROM help_requests
           WHERE assigned_volunteer_id IS NOT NULL
             AND status IN ('open', 'new', 'dispatched', 'assigned')"""
    ).fetchall()
    busy_ids = {r["assigned_volunteer_id"] for r in busy_rows if r["assigned_volunteer_id"]}

    real_rows = conn.execute(
        "SELECT * FROM volunteers WHERE verified = 1 AND revoked = 0 ORDER BY verified_at ASC, id ASC"
    ).fetchall()
    real_vols = [serialize_volunteer(r, include_token=False) for r in real_rows]

    if target_request_id is not None:
        open_rows = conn.execute(
            "SELECT * FROM help_requests WHERE id = ? AND status IN ('open', 'new') AND assigned_volunteer_id IS NULL",
            (target_request_id,),
        ).fetchall()
    else:
        open_rows = conn.execute(
            """SELECT * FROM help_requests
               WHERE status IN ('open', 'new') AND assigned_volunteer_id IS NULL
               ORDER BY CASE need_type WHEN 'medical' THEN 0 WHEN 'rescue' THEN 1 ELSE 2 END,
                        created_at ASC, id ASC"""
        ).fetchall()

    assigned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for req in open_rows:
        match = find_best_nearby_volunteer(
            location_id=req["location"],
            need_type=req["need_type"],
            busy_volunteer_ids=busy_ids,
            real_volunteers=real_vols,
        )
        if not match:
            skipped.append({"request_id": req["id"], "location": req["location"], "need_type": req["need_type"], "reason": "No suitable free volunteer within 150 km."})
            continue
        conn.execute(
            """UPDATE help_requests
               SET status='assigned', assigned_volunteer_id=?, assigned_volunteer_name=?,
                   assigned_at=?, assignment_expires_at=?, volunteer_response='pending',
                   volunteer_responded_at=NULL, updated_at=?
               WHERE id=?""",
            (match["volunteer_id"], match["name"], now, expires_at, now, req["id"]),
        )
        busy_ids.add(match["volunteer_id"])
        log_audit(
            conn=conn,
            actor=actor,
            action="volunteer_auto_assigned",
            entity_type="help_request",
            entity_id=req["id"],
            details={
                "request_location": req["location"],
                "volunteer_id": match["volunteer_id"],
                "volunteer_location": match["location"],
                "distance_km": match["distance_km"],
                "reason": match["reason"],
                "is_demo": match["is_demo"],
                "expires_at": expires_at,
            },
        )
        assigned.append(
            {
                "request_id": req["id"],
                "location": req["location"],
                "need_type": req["need_type"],
                "volunteer_id": match["volunteer_id"],
                "volunteer_name": match["name"],
                "volunteer_location": match["location"],
                "distance_km": match["distance_km"],
                "reason": match["reason"],
                "is_demo": match["is_demo"],
            }
        )
    return {"assigned_count": len(assigned), "skipped_count": len(skipped), "assigned": assigned, "skipped": skipped}


@app.post("/api/coordinator/help-requests/auto-assign")
def api_auto_assign_volunteers(
    actor: str = Depends(require_coordinator),
) -> dict[str, Any]:
    """One-click automated allocation of all open unassigned help requests to nearest free volunteers."""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        return _auto_allocate_requests(conn, actor=actor)


@app.get("/api/coordinator/auto-assign/status")
def api_auto_assign_status(
    _actor: str = Depends(require_coordinator),
) -> dict[str, bool]:
    with _auto_assign_lock:
        return {"enabled": _auto_assign_enabled}


@app.post("/api/coordinator/auto-assign/toggle")
def api_auto_assign_toggle(
    payload: dict[str, Any],
    actor: str = Depends(require_coordinator),
) -> dict[str, bool]:
    global _auto_assign_enabled
    enabled = bool(payload.get("enabled", False))
    with _auto_assign_lock:
        _auto_assign_enabled = enabled
    with get_conn() as conn:
        log_audit(conn, actor, "auto_assign_toggled", "system", None, {"enabled": enabled})
    return {"enabled": enabled}
