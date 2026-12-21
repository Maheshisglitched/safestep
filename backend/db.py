"""SQLite persistence layer using parameterized queries only."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.config import DATABASE_PATH


def utc_now_iso() -> str:
    """Return current UTC time formatted as ISO-8601 string."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row_factory set to sqlite3.Row."""
    path = db_path or DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=12)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Create SafeStep tables if they do not already exist."""
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS practice_resources (
                id INTEGER PRIMARY KEY AUTOINCREMENT, location TEXT NOT NULL,
                kind TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL,
                created_at TEXT NOT NULL, expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS emergency_broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_broadcasts_active
                ON emergency_broadcasts (status, location, expires_at);
            CREATE TABLE IF NOT EXISTS sensor_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                source TEXT NOT NULL,
                is_simulated INTEGER NOT NULL DEFAULT 0,
                scenario TEXT,
                raw_json TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_snapshots_location
                ON sensor_snapshots (location, fetched_at DESC);

            CREATE TABLE IF NOT EXISTS plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                primary_hazard TEXT NOT NULL,
                is_demo_indicator INTEGER NOT NULL DEFAULT 0,
                reasons_json TEXT NOT NULL,
                action_ids_json TEXT NOT NULL,
                role_action_ids_json TEXT,
                messages_json TEXT NOT NULL,
                status TEXT NOT NULL,
                is_simulated INTEGER NOT NULL DEFAULT 0,
                scenario TEXT,
                data_source TEXT NOT NULL,
                used_gemini INTEGER NOT NULL DEFAULT 0,
                planner_reason TEXT,
                fallback_reason TEXT,
                template_messages_json TEXT,
                pipeline_steps_json TEXT,
                reviewer_note TEXT,
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                published_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_plans_location_created
                ON plans (location, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_plans_status
                ON plans (status, created_at DESC);

            CREATE TABLE IF NOT EXISTS help_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                reporter_name TEXT NOT NULL DEFAULT '',
                contact TEXT,
                need_type TEXT NOT NULL,
                landmark TEXT NOT NULL DEFAULT '',
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                latitude REAL,
                longitude REAL,
                gps_accuracy_m REAL,
                reported_at TEXT,
                client_request_id TEXT,
                assigned_volunteer_id TEXT,
                assigned_volunteer_name TEXT,
                assigned_at TEXT,
                assignment_expires_at TEXT,
                volunteer_response TEXT,
                volunteer_responded_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_help_location_status
                ON help_requests (location, status, created_at DESC);

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id INTEGER,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_created
                ON audit_log (created_at DESC);

            CREATE TABLE IF NOT EXISTS monsoon_cache (
                location TEXT PRIMARY KEY,
                monsoon_year INTEGER NOT NULL,
                current_mm REAL NOT NULL,
                avg_10yr_mm REAL NOT NULL,
                deficit_pct REAL NOT NULL,
                years_used INTEGER NOT NULL,
                fetched_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS watch_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger TEXT NOT NULL,
                location TEXT NOT NULL,
                location_name TEXT NOT NULL,
                previous_risk TEXT,
                new_risk TEXT NOT NULL,
                primary_hazard TEXT NOT NULL,
                plan_id INTEGER,
                what_it_saw TEXT NOT NULL,
                what_it_decided TEXT NOT NULL,
                why TEXT NOT NULL,
                needs_human TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_watch_created
                ON watch_events (created_at DESC);

            CREATE TABLE IF NOT EXISTS volunteers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                location TEXT NOT NULL,
                skills_json TEXT NOT NULL,
                consent INTEGER NOT NULL DEFAULT 0,
                verified INTEGER NOT NULL DEFAULT 0,
                revoked INTEGER NOT NULL DEFAULT 0,
                access_token TEXT UNIQUE,
                created_at TEXT NOT NULL,
                verified_at TEXT,
                revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_volunteers_location
                ON volunteers (location, verified, revoked);

            CREATE TABLE IF NOT EXISTS community_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                report_type TEXT NOT NULL,
                device_id TEXT NOT NULL,
                client_report_id TEXT UNIQUE,
                status TEXT NOT NULL DEFAULT 'unverified',
                created_at TEXT NOT NULL,
                reviewed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_reports_location_status
                ON community_reports (location, status, created_at DESC);

            CREATE TABLE IF NOT EXISTS safe_checkins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                location TEXT NOT NULL,
                device_id TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (plan_id, device_id)
            );
            CREATE INDEX IF NOT EXISTS idx_checkins_location
                ON safe_checkins (location, plan_id);
            """
        )
        # Legacy reports do not have reliable provenance. Treat them as practice data.
        report_cols = {r["name"] for r in conn.execute("PRAGMA table_info(community_reports)")}
        if "is_simulated" not in report_cols:
            conn.execute(
                "ALTER TABLE community_reports ADD COLUMN is_simulated INTEGER NOT NULL DEFAULT 1"
            )
        # Non-destructive column upgrades for existing Phase 1 SQLite files.
        existing_cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(help_requests)").fetchall()
        }
        upgrades = {
            "latitude": "REAL",
            "longitude": "REAL",
            "gps_accuracy_m": "REAL",
            "reported_at": "TEXT",
            "client_request_id": "TEXT",
            "assigned_volunteer_id": "TEXT",
            "assigned_volunteer_name": "TEXT",
            "assigned_at": "TEXT",
            "assignment_expires_at": "TEXT",
            "volunteer_response": "TEXT",
            "volunteer_responded_at": "TEXT",
        }
        for col_name, col_type in upgrades.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE help_requests ADD COLUMN {col_name} {col_type}")

        plan_cols = {r["name"] for r in conn.execute("PRAGMA table_info(plans)").fetchall()}
        plan_upgrades = {
            "metrics_json": "TEXT",
            "observed_at": "TEXT",
            "expires_at": "TEXT",
            "planner_reason": "TEXT",
            "fallback_reason": "TEXT",
            "template_messages_json": "TEXT",
            "pipeline_steps_json": "TEXT",
            "role_action_ids_json": "TEXT",
        }
        for col_name, col_type in plan_upgrades.items():
            if col_name not in plan_cols:
                conn.execute(f"ALTER TABLE plans ADD COLUMN {col_name} {col_type}")
        # Keep the non-personal case history but discard old contact/location details.
        conn.executescript(
            """
            CREATE TRIGGER IF NOT EXISTS clear_closed_help_details
              AFTER UPDATE OF status ON help_requests
              WHEN NEW.status IN ('resolved', 'cancelled')
              BEGIN
                UPDATE help_requests SET reporter_name='', contact=NULL, notes=NULL, landmark='',
                    latitude=NULL, longitude=NULL, gps_accuracy_m=NULL
                WHERE id=NEW.id;
              END;
            """
        )
        # Legacy plans had no trustworthy expiry or bound metric snapshot.
        conn.execute(
            """UPDATE plans SET status='expired'
            WHERE status IN ('published','pending_approval') AND expires_at IS NULL"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_help_client ON help_requests(client_request_id)"
        )


def log_audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: int | None,
    details: dict[str, Any],
) -> None:
    """Append an immutable entry to audit_log."""
    conn.execute(
        """
        INSERT INTO audit_log (actor, action, entity_type, entity_id, details_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (actor, action, entity_type, entity_id, json.dumps(details), utc_now_iso()),
    )


def save_snapshot(
    conn: sqlite3.Connection,
    location: str,
    source: str,
    is_simulated: bool,
    scenario: str | None,
    raw_data: dict[str, Any],
) -> int:
    """Persist a sensor snapshot and return its ID."""
    cur = conn.execute(
        """
        INSERT INTO sensor_snapshots (location, source, is_simulated, scenario, raw_json, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (location, source, int(is_simulated), scenario, json.dumps(raw_data), utc_now_iso()),
    )
    return int(cur.lastrowid)


def get_latest_live_snapshot(conn: sqlite3.Connection, location: str) -> dict[str, Any] | None:
    """Return the most recent non-simulated live snapshot for a location, if any."""
    row = conn.execute(
        """
        SELECT raw_json, fetched_at, source
        FROM sensor_snapshots
        WHERE location = ? AND is_simulated = 0 AND source = 'live'
        ORDER BY id DESC
        LIMIT 1
        """,
        (location,),
    ).fetchone()
    if not row:
        return None
    return {
        "metrics": json.loads(row["raw_json"]),
        "fetched_at": row["fetched_at"],
        "source": row["source"],
    }


def save_monsoon_cache(
    conn: sqlite3.Connection,
    location: str,
    monsoon_year: int,
    current_mm: float,
    avg_10yr_mm: float,
    deficit_pct: float,
    years_used: int,
) -> None:
    """Cache June–September monsoon comparison stats for a location."""
    conn.execute(
        """
        INSERT OR REPLACE INTO monsoon_cache
            (location, monsoon_year, current_mm, avg_10yr_mm, deficit_pct, years_used, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (location, monsoon_year, current_mm, avg_10yr_mm, deficit_pct, years_used, utc_now_iso()),
    )


def get_monsoon_cache(conn: sqlite3.Connection, location: str) -> dict[str, Any] | None:
    """Return cached monsoon comparison stats for a location, if present."""
    row = conn.execute(
        "SELECT * FROM monsoon_cache WHERE location = ?",
        (location,),
    ).fetchone()
    if not row:
        return None
    return dict(row)


def count_recent_water_reports(conn: sqlite3.Connection, location: str) -> int:
    """Verified local water reports during the last day. No sensitive help data."""
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM community_reports
        WHERE location = ? AND report_type = 'no_water' AND status='verified' AND is_simulated=0
            AND created_at >= strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 day')
        """,
        (location,),
    ).fetchone()
    return int(row["cnt"]) if row else 0


def serialize_plan(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a plans DB row to a JSON-serializable dict."""
    keys = row.keys()
    messages = json.loads(row["messages_json"])
    raw_tpl = row["template_messages_json"] if "template_messages_json" in keys else None
    raw_steps = row["pipeline_steps_json"] if "pipeline_steps_json" in keys else None
    raw_role_ids = row["role_action_ids_json"] if "role_action_ids_json" in keys else None
    return {
        "id": row["id"],
        "location": row["location"],
        "metrics": json.loads(row["metrics_json"] or "{}"),
        "observed_at": row["observed_at"],
        "expires_at": row["expires_at"],
        "stale": not row["expires_at"]
        or row["expires_at"] <= utc_now_iso()
        or row["status"] not in ("published", "pending_approval"),
        "risk_level": row["risk_level"],
        "primary_hazard": row["primary_hazard"],
        "is_demo_indicator": bool(row["is_demo_indicator"]),
        "reasons": json.loads(row["reasons_json"]),
        "action_ids": json.loads(row["action_ids_json"]),
        "role_action_ids": json.loads(raw_role_ids) if raw_role_ids else None,
        "messages": messages,
        "template_messages": json.loads(raw_tpl) if raw_tpl else messages,
        "status": row["status"],
        "is_simulated": bool(row["is_simulated"]),
        "scenario": row["scenario"],
        "data_source": row["data_source"],
        "used_gemini": bool(row["used_gemini"]),
        "planner_reason": row["planner_reason"] if "planner_reason" in keys else None,
        "fallback_reason": row["fallback_reason"] if "fallback_reason" in keys else None,
        "pipeline_steps": json.loads(raw_steps) if raw_steps else [],
        "reviewer_note": row["reviewer_note"],
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
        "published_at": row["published_at"],
    }


def serialize_help_request(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a help_requests DB row to a JSON-serializable dict."""
    keys = row.keys()
    raw_status = row["status"]
    label_map = {
        "open": "New",
        "new": "New",
        "dispatched": "Assigned",
        "assigned": "Assigned",
        "resolved": "Resolved",
        "cancelled": "Cancelled",
    }
    return {
        "id": row["id"],
        "location": row["location"],
        "reporter_name": row["reporter_name"],
        "contact": row["contact"],
        "need_type": row["need_type"],
        "landmark": row["landmark"],
        "notes": row["notes"],
        "status": raw_status,
        "status_label": label_map.get(raw_status, raw_status),
        "latitude": row["latitude"] if "latitude" in keys else None,
        "longitude": row["longitude"] if "longitude" in keys else None,
        "gps_accuracy_m": row["gps_accuracy_m"] if "gps_accuracy_m" in keys else None,
        "reported_at": row["reported_at"] if "reported_at" in keys else None,
        "client_request_id": row["client_request_id"] if "client_request_id" in keys else None,
        "assigned_volunteer_id": row["assigned_volunteer_id"]
        if "assigned_volunteer_id" in keys
        else None,
        "assigned_volunteer_name": row["assigned_volunteer_name"]
        if "assigned_volunteer_name" in keys
        else None,
        "assigned_at": row["assigned_at"] if "assigned_at" in keys else None,
        "assignment_expires_at": row["assignment_expires_at"]
        if "assignment_expires_at" in keys
        else None,
        "volunteer_response": row["volunteer_response"] if "volunteer_response" in keys else None,
        "volunteer_responded_at": row["volunteer_responded_at"]
        if "volunteer_responded_at" in keys
        else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def serialize_volunteer(row: sqlite3.Row, include_token: bool = False) -> dict[str, Any]:
    """Convert a volunteers DB row to a JSON-serializable dict."""
    data: dict[str, Any] = {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "location": row["location"],
        "skills": json.loads(row["skills_json"]),
        "consent": bool(row["consent"]),
        "verified": bool(row["verified"]),
        "revoked": bool(row["revoked"]),
        "is_demo": False,
        "created_at": row["created_at"],
        "verified_at": row["verified_at"],
        "revoked_at": row["revoked_at"],
    }
    if include_token and row["access_token"]:
        data["access_token"] = row["access_token"]
        data["access_link"] = f"/volunteer#token={row['access_token']}"
    return data


def serialize_community_report(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a community_reports DB row to a JSON-serializable dict."""
    return {
        "id": row["id"],
        "location": row["location"],
        "report_type": row["report_type"],
        "is_simulated": bool(row["is_simulated"]),
        "status": row["status"],
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
    }


def serialize_audit(row: sqlite3.Row) -> dict[str, Any]:
    """Convert an audit_log DB row to a JSON-serializable dict."""
    return {
        "id": row["id"],
        "actor": row["actor"],
        "action": row["action"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "details": json.loads(row["details_json"]),
        "created_at": row["created_at"],
    }


def log_watch_event(
    conn: sqlite3.Connection,
    *,
    trigger: str,
    location: str,
    location_name: str,
    previous_risk: str | None,
    new_risk: str,
    primary_hazard: str,
    plan_id: int | None,
    what_it_saw: str,
    what_it_decided: str,
    why: str,
    needs_human: str,
) -> int:
    """Persist a structured Watch Agent timeline entry."""
    cur = conn.execute(
        """
        INSERT INTO watch_events (
            trigger, location, location_name, previous_risk, new_risk,
            primary_hazard, plan_id, what_it_saw, what_it_decided,
            why, needs_human, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trigger,
            location,
            location_name,
            previous_risk,
            new_risk,
            primary_hazard,
            plan_id,
            what_it_saw,
            what_it_decided,
            why,
            needs_human,
            utc_now_iso(),
        ),
    )
    return int(cur.lastrowid)


def serialize_watch_event(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a watch_events DB row to a JSON-serializable dict."""
    return {
        "id": row["id"],
        "trigger": row["trigger"],
        "location": row["location"],
        "location_name": row["location_name"],
        "previous_risk": row["previous_risk"],
        "new_risk": row["new_risk"],
        "primary_hazard": row["primary_hazard"],
        "plan_id": row["plan_id"],
        "what_it_saw": row["what_it_saw"],
        "what_it_decided": row["what_it_decided"],
        "why": row["why"],
        "needs_human": row["needs_human"],
        "created_at": row["created_at"],
    }
