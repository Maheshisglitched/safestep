"""Stage 3: Planner — selects 3 actions strictly from data/playbook.json."""

from __future__ import annotations

from typing import Any

from backend.config import get_playbook_actions_map, load_playbook


def get_allowed_actions(primary_hazard: str) -> list[dict[str, Any]]:
    """Return all playbook actions allowed for the given hazard.

    If a hazard has fewer than 3 specific actions, supplement with `general` actions.
    """
    actions = load_playbook()["actions"]
    hazard_actions = [a for a in actions if a["hazard"] == primary_hazard]
    if len(hazard_actions) >= 3:
        return hazard_actions
    general_actions = [a for a in actions if a["hazard"] == "general"]
    return hazard_actions + general_actions


def select_actions(primary_hazard: str, count: int = 3) -> list[str]:
    """Deterministic fallback: select `count` valid action IDs from playbook.json."""
    allowed = get_allowed_actions(primary_hazard)
    return [a["id"] for a in allowed[:count]]


def validate_action_ids(action_ids: list[str]) -> list[str]:
    """Ensure every action ID exists in playbook.json and exactly 3 are provided."""
    action_map = get_playbook_actions_map()
    if len(action_ids) != 3:
        raise ValueError("Exactly 3 playbook actions must be selected.")
    if len(set(action_ids)) != 3:
        raise ValueError("Please select 3 distinct playbook actions.")
    invalid = [aid for aid in action_ids if aid not in action_map]
    if invalid:
        raise ValueError(f"Unknown playbook action ID(s): {', '.join(invalid)}")
    return action_ids


def resolve_actions(action_ids: list[str]) -> list[dict[str, Any]]:
    """Expand valid action IDs into full playbook action dicts."""
    action_map = get_playbook_actions_map()
    return [action_map[aid] for aid in action_ids if aid in action_map]


def select_actions_for_role(
    primary_hazard: str,
    role: str,
    preferred_ids: list[str] | None = None,
    count: int = 3,
) -> list[dict[str, Any]]:
    """Filter approved playbook actions for a citizen role without changing risk level.

    Order of preference (always strictly from playbook.json):
    1. Plan's approved action IDs that match the selected role.
    2. Other playbook actions for the same hazard matching the selected role.
    3. General playbook actions matching the selected role (so normal/low-risk days
       always show 3 role-specific actions too).
    """
    effective_hazard = "general" if primary_hazard == "unavailable" else primary_hazard
    action_map = get_playbook_actions_map()
    all_actions = load_playbook()["actions"]

    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(action: dict[str, Any]) -> None:
        if action["id"] not in seen and len(chosen) < count:
            seen.add(action["id"])
            chosen.append(action)

    # 1. Approved plan actions tagged for this role
    for aid in preferred_ids or []:
        act = action_map.get(aid)
        if act and role in act.get("roles", []):
            _add(act)

    # 2. Other hazard-specific playbook actions tagged for this role
    for act in all_actions:
        if act["hazard"] == effective_hazard and role in act.get("roles", []):
            _add(act)

    # 3. General playbook actions tagged for this role
    for act in all_actions:
        if act["hazard"] == "general" and role in act.get("roles", []):
            _add(act)

    return chosen[:count]


ALL_ROLES = ("resident", "commuter", "farmer", "elderly")


def build_role_action_ids(
    primary_hazard: str,
    preferred_ids: list[str] | None = None,
    count: int = 3,
) -> dict[str, list[str]]:
    """Precompute the exact playbook action IDs shown to every citizen role.

    Stored with the plan so a coordinator's approval explicitly covers all 4 roles.
    """
    return {
        role: [
            a["id"]
            for a in select_actions_for_role(
                primary_hazard=primary_hazard,
                role=role,
                preferred_ids=preferred_ids,
                count=count,
            )
        ]
        for role in ALL_ROLES
    }
