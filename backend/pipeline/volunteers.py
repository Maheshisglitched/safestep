"""Deterministic demo volunteer suggestion engine (no LLM, never auto-assigns)."""

from __future__ import annotations

import json
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from typing import Any

from backend.config import DATA_DIR, get_location_map

VOLUNTEERS_PATH = DATA_DIR / "volunteers.json"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return round(2 * r * asin(sqrt(max(0.0, min(1.0, a)))), 1)


@lru_cache(maxsize=1)
def load_volunteers() -> list[dict[str, Any]]:
    """Load demo volunteers from data/volunteers.json."""
    with VOLUNTEERS_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_volunteer_map() -> dict[str, dict[str, Any]]:
    """Return mapping of volunteer_id -> volunteer dict."""
    return {v["id"]: v for v in load_volunteers()}


def suggest_volunteer(
    location_id: str,
    location_name: str,
    need_type: str,
    busy_volunteer_ids: set[str],
    real_volunteers: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Suggest the best available volunteer (verified real first, then demo) and explain why."""
    active_real = [
        v
        for v in (real_volunteers or [])
        if v["location"] == location_id
        and v.get("verified")
        and not v.get("revoked")
        and v["id"] not in busy_volunteer_ids
    ]
    local_demo = [
        v
        for v in load_volunteers()
        if v["location"] == location_id and v["id"] not in busy_volunteer_ids
    ]
    candidates = active_real + local_demo
    if not candidates:
        return None

    def _fmt(v: dict[str, Any], why_detail: str) -> dict[str, Any]:
        is_demo = bool(v.get("is_demo", True))
        tag = "Demo volunteer" if is_demo else "Verified volunteer"
        return {
            "volunteer_id": v["id"],
            "name": v["name"],
            "skills": v.get("skills", []),
            "is_demo": is_demo,
            "reason": f"{tag} in {location_name} — {why_detail}",
        }

    # 1. Exact skill match (verified real candidates checked before demo)
    for v in candidates:
        if need_type in v.get("skills", []):
            return _fmt(v, f"available and matches '{need_type}' skill.")

    if need_type in ("medical", "rescue"):
        return None

    # 2. General support skill match
    for v in candidates:
        if "general" in v.get("skills", []):
            return _fmt(
                v,
                f"available with 'general' support skill (no exact '{need_type}' match free).",
            )

    # 3. Any available local volunteer
    return _fmt(candidates[0], "only available local option right now.")


def find_best_nearby_volunteer(
    location_id: str,
    need_type: str,
    busy_volunteer_ids: set[str],
    real_volunteers: list[dict[str, Any]],
    *,
    max_cross_city_km: float = 150.0,
    include_demo: bool = True,
) -> dict[str, Any] | None:
    """Pick the best free skill-matched volunteer, preferring same city then nearest city."""
    loc_map = get_location_map()
    req_loc = loc_map.get(location_id)
    urgent = need_type in ("medical", "rescue")

    active_real = [
        {**v, "is_demo": False}
        for v in real_volunteers
        if v.get("verified") and not v.get("revoked") and v["id"] not in busy_volunteer_ids
    ]
    demo_pool = (
        [
            {**v, "is_demo": True}
            for v in load_volunteers()
            if v["id"] not in busy_volunteer_ids
        ]
        if include_demo
        else []
    )
    pool = active_real + demo_pool
    if not pool:
        return None

    scored: list[tuple[tuple[int, int, float, int], dict[str, Any], float, str]] = []
    for v in pool:
        skills = v.get("skills", [])
        if urgent and need_type not in skills:
            continue
        same_city = v["location"] == location_id
        vol_loc = loc_map.get(v["location"])
        if same_city:
            dist_km = 0.0
        elif req_loc and vol_loc:
            dist_km = haversine_km(req_loc["lat"], req_loc["lon"], vol_loc["lat"], vol_loc["lon"])
            if dist_km > max_cross_city_km:
                continue
        else:
            continue

        if need_type in skills:
            skill_rank = 0
            skill_note = f"exact '{need_type}' skill match"
        elif "general" in skills or "other" in skills:
            skill_rank = 1
            skill_note = "general support skill match"
        else:
            skill_rank = 2
            skill_note = "available nearby volunteer"

        real_rank = 0 if not v["is_demo"] else 1
        city_rank = 0 if same_city else 1
        loc_note = f"same city ({v['location']})" if same_city else f"nearby city {v['location']} (~{dist_km} km)"
        scored.append(
            (
                (city_rank, real_rank, dist_km, skill_rank),
                v,
                dist_km,
                f"{skill_note}, {loc_note}",
            )
        )

    if not scored:
        return None
    scored.sort(key=lambda item: item[0])
    _, best, dist_km, reason = scored[0]
    return {
        "volunteer_id": best["id"],
        "name": best["name"],
        "location": best["location"],
        "skills": best.get("skills", []),
        "is_demo": bool(best["is_demo"]),
        "distance_km": dist_km,
        "reason": reason,
    }
