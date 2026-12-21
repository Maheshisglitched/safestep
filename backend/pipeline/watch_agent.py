"""Autonomous Watch Agent: checks all locations every WATCH_INTERVAL_SECONDS (default 900).

Strict safety guarantees:
- Checks live data only (never mixes with or overwrites simulated plans).
- Calls Gemini ONLY when risk level or primary hazard changes.
- NEVER publishes High/Severe plans itself (always pending_approval).
- NEVER creates duplicate pending plans for the same (location, primary_hazard).
- NEVER treats missing data as Low (records 'Data unavailable').
- One failed location NEVER stops the loop.
- Tracks last_check_at and next_check_at for the coordinator UI.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any

from backend import config
from backend.db import get_conn, log_audit, log_watch_event, serialize_watch_event

# The local launcher uses one server process. All runs share a lock and a
# single deadline, so a manual check also resets the automatic countdown.
_cycle_lock = Lock()
_guard = Lock()
_state: dict[str, Any] = {}


class WatchBusy(Exception):
    """A weather check is already in progress."""


def clock() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def schedule(enabled: bool) -> None:
    with _guard:
        first = min(config.WATCH_INTERVAL_SECONDS, 15)
        _state.update(
            enabled=enabled,
            running=False,
            checked=0,
            fresh=0,
            last_check_at=None,
            last_error=False,
            trigger=None,
            next_check_at=(clock() + timedelta(seconds=first)).isoformat() if enabled else None,
        )


schedule(False)


def get_watch_status() -> dict[str, Any]:
    with _guard:
        return {
            **_state,
            "interval_seconds": config.WATCH_INTERVAL_SECONDS,
            "interval_minutes": round(config.WATCH_INTERVAL_SECONDS / 60, 1),
            "total": len(config.load_locations()),
        }


def due() -> bool:
    status = get_watch_status()
    return bool(
        status["enabled"]
        and not status["running"]
        and status["next_check_at"]
        and datetime.fromisoformat(status["next_check_at"]) <= clock()
    )


def run_watch_cycle(
    execute_pipeline_fn: Callable[..., dict[str, Any]],
    trigger: str = "scheduled",
) -> list[dict[str, Any]]:
    if not _cycle_lock.acquire(blocking=False):
        raise WatchBusy()
    try:
        if trigger == "timer" and not due():
            return []
        if trigger == "timer":
            trigger = "scheduled"
        with _guard:
            _state.update(
                running=True,
                trigger=trigger,
                checked=0,
                fresh=0,
                next_check_at=None,
                last_error=False,
            )
        ok = False
        try:
            events = _scan(execute_pipeline_fn, trigger)
            ok = True
            return events
        finally:
            now = clock()
            with _guard:
                _state.update(
                    running=False,
                    last_error=not ok,
                    last_check_at=now.isoformat() if ok else _state["last_check_at"],
                    next_check_at=(
                        now + timedelta(seconds=config.WATCH_INTERVAL_SECONDS)
                    ).isoformat(),
                )
    finally:
        _cycle_lock.release()


def _scan(execute_pipeline_fn, trigger):
    events: list[dict[str, Any]] = []

    for loc in config.load_locations():
        loc_id = loc["id"]
        loc_name = loc["name"]

        try:
            # Read previous non-simulated risk state before checking live data.
            with get_conn() as conn:
                prev_row = conn.execute(
                    """
                    SELECT id, risk_level, primary_hazard, status
                    FROM plans
                    WHERE location = ? AND is_simulated = 0
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (loc_id,),
                ).fetchone()
                existing_pending_row = conn.execute(
                    """
                    SELECT id, primary_hazard
                    FROM plans
                    WHERE location = ? AND is_simulated = 0 AND status = 'pending_approval'
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (loc_id,),
                ).fetchone()

            prev_risk = prev_row["risk_level"] if prev_row else None
            prev_hazard = prev_row["primary_hazard"] if prev_row else None
            had_pending_id = existing_pending_row["id"] if existing_pending_row else None

            # Call Gemini ONLY when risk level or primary hazard changes.
            plan = execute_pipeline_fn(
                loc_id,
                None,
                gemini_only_on_change=True,
                prev_risk=prev_risk,
                prev_hazard=prev_hazard,
            )
            new_risk = plan["risk_level"]
            new_hazard = plan["primary_hazard"]
            source = plan["data_source"]
            plan_id = plan.get("id")
            reasons_str = "; ".join(plan.get("reasons", [])) or "No threshold exceeded."

            if source == "unavailable" or new_risk == "Data unavailable":
                what_it_saw = (
                    f"{loc_name}: no current usable assessment ({plan.get('status', source)})."
                )
                what_it_decided = "Recorded Data unavailable (never treated as Low)."
                why = reasons_str
                needs_human = "Check internet / Open-Meteo availability and retry later."
            elif new_risk in ("High", "Severe") and plan.get("status") == "published":
                what_it_saw = f"{loc_name} ({source}): {new_risk} {new_hazard}."
                what_it_decided = (
                    f"Retained coordinator approval on plan #{plan_id} for unchanged evidence."
                )
                why = reasons_str
                needs_human = "Monitor expiry and data freshness."
            elif new_risk in ("High", "Severe"):
                changed = prev_risk != new_risk or prev_hazard != new_hazard
                change_note = (
                    f"Risk changed {prev_risk or 'None'} → {new_risk}."
                    if changed
                    else f"Risk remained {new_risk} (Gemini skipped)."
                )
                what_it_saw = f"{loc_name} ({source}): {new_risk} {new_hazard}. {change_note}"
                if had_pending_id and plan_id == had_pending_id:
                    what_it_decided = (
                        f"Updated existing pending draft #{plan_id} (no duplicate created)."
                    )
                else:
                    what_it_decided = f"Drafted pending plan #{plan_id} — held for human approval (never auto-published)."
                why = reasons_str
                needs_human = (
                    f"Coordinator: Approve, Edit, or Reject pending plan #{plan_id} for {loc_name}."
                )
            else:
                changed = prev_risk != new_risk or prev_hazard != new_hazard
                what_it_saw = f"{loc_name} ({source}): {new_risk} {new_hazard}" + (
                    f" (changed from {prev_risk or 'None'})."
                    if changed
                    else " (unchanged; Gemini skipped)."
                )
                what_it_decided = (
                    f"Updated live status (plan #{plan_id}); no High/Severe draft needed."
                )
                why = reasons_str
                needs_human = "No action needed."
        except Exception as exc:
            # One failed location must NEVER stop the watch loop.
            prev_risk = None
            new_risk = "Data unavailable"
            new_hazard = "unavailable"
            source = "error"
            plan_id = None
            what_it_saw = f"{loc_name}: watch check raised an unexpected error."
            what_it_decided = "Recorded Data unavailable (loop continued to next location)."
            why = f"Error: {type(exc).__name__}"
            needs_human = "Check server logs and connectivity."

        with get_conn() as conn:
            event_id = log_watch_event(
                conn=conn,
                trigger=trigger,
                location=loc_id,
                location_name=loc_name,
                previous_risk=prev_risk,
                new_risk=new_risk,
                primary_hazard=new_hazard,
                plan_id=plan_id,
                what_it_saw=what_it_saw,
                what_it_decided=what_it_decided,
                why=why,
                needs_human=needs_human,
            )
            log_audit(
                conn=conn,
                actor="watch_agent",
                action="watch_location_checked",
                entity_type="watch_event",
                entity_id=event_id,
                details={
                    "trigger": trigger,
                    "location": loc_id,
                    "previous_risk": prev_risk,
                    "new_risk": new_risk,
                    "data_source": source,
                    "plan_id": plan_id,
                },
            )
            row = conn.execute("SELECT * FROM watch_events WHERE id = ?", (event_id,)).fetchone()
            events.append(serialize_watch_event(row))

        with _guard:
            _state["checked"] = len(events)
            _state["fresh"] += int(source == "live" and new_risk != "Data unavailable")

    return events
