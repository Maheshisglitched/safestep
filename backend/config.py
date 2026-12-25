"""Configuration and JSON data loaders for SafeStep."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
LOCATIONS_PATH = DATA_DIR / "locations.json"
INDIA_REGIONS_PATH = DATA_DIR / "india_regions.json"
PLAYBOOK_PATH = DATA_DIR / "playbook.json"
FRONTEND_DIR = BASE_DIR / "frontend"

IS_VERCEL = os.getenv("VERCEL") == "1" or bool(os.getenv("VERCEL_ENV"))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
CRON_SECRET = os.getenv("CRON_SECRET", "").strip()

_raw_db_path = os.getenv("DATABASE_PATH", "").strip()
if _raw_db_path:
    DATABASE_PATH = Path(_raw_db_path)
    if not DATABASE_PATH.is_absolute():
        DATABASE_PATH = (BASE_DIR / DATABASE_PATH).resolve()
elif IS_VERCEL:
    # Vercel deployment directory (/var/task) is read-only; /tmp is writable per instance only.
    DATABASE_PATH = Path("/tmp/safestep.db")
else:
    DATABASE_PATH = (DATA_DIR / "safestep.db").resolve()

if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    DB_PERSISTENCE = "postgres-configured-schema-ready"
elif IS_VERCEL and not _raw_db_path:
    DB_PERSISTENCE = "ephemeral-tmp"
else:
    DB_PERSISTENCE = "local-sqlite"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip()
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "10"))
COORDINATOR_PIN = os.getenv("COORDINATOR_PIN", "").strip()
DEMO_SMS_NUMBER = os.getenv("DEMO_SMS_NUMBER", "").strip()
OPEN_METEO_TIMEOUT_SECONDS = float(os.getenv("OPEN_METEO_TIMEOUT_SECONDS", "8"))
WATCH_INTERVAL_SECONDS = max(10, int(os.getenv("WATCH_INTERVAL_SECONDS", "900")))


@lru_cache(maxsize=1)
def load_locations() -> list[dict[str, Any]]:
    """Load all configured locations from data/locations.json."""
    with LOCATIONS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def load_india_regions() -> list[dict[str, Any]]:
    """Load all Indian states, union territories, and districts."""
    with INDIA_REGIONS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_location_map() -> dict[str, dict[str, Any]]:
    """Return mapping of location_id -> location metadata."""
    return {loc["id"]: loc for loc in load_locations()}


def get_location(location_id: str) -> dict[str, Any] | None:
    """Look up a single location by ID."""
    return get_location_map().get(location_id)


@lru_cache(maxsize=1)
def load_playbook() -> dict[str, Any]:
    """Load the approved action playbook from data/playbook.json."""
    with PLAYBOOK_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_playbook_actions_map() -> dict[str, dict[str, Any]]:
    """Return mapping of action_id -> playbook action object."""
    return {action["id"]: action for action in load_playbook()["actions"]}
