"""Pydantic request and response schemas for SafeStep."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ScenarioType = Literal[
    "heatwave", "flash_flood", "smog", "water_scarcity", "clear", "night", "storm", "wind", "cloudy"
]
DecisionType = Literal["approve", "edit", "reject"]
HelpStatusType = Literal["open", "new", "dispatched", "assigned", "resolved"]
NeedType = Literal[
    "medical",
    "water",
    "shelter",
    "rescue",
    "supplies",
    "other",
    "earthquake",
    "cyclone",
    "landslide",
    "fire",
    "tsunami",
    "lightning",
    "heatwave",
    "cold_wave",
    "smog",
    "dust_storm",
]


class PipelineRunRequest(BaseModel):
    location: str = Field(..., min_length=1, max_length=64)
    simulate_scenario: ScenarioType | None = None


class HelpRequestCreate(BaseModel):
    location: str = Field(..., min_length=1, max_length=64)
    need_type: NeedType
    reporter_name: str | None = Field(default="", max_length=100)
    contact: str | None = Field(default=None, max_length=40)
    landmark: str | None = Field(default="", max_length=200)
    notes: str | None = Field(default=None, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: float | None = Field(default=None, ge=0)
    reported_at: str | None = Field(default=None, max_length=64)
    client_request_id: str | None = Field(default=None, max_length=80)


class HelpRequestDetailsUpdate(BaseModel):
    client_request_id: str = Field(..., min_length=1, max_length=80)
    reporter_name: str | None = Field(default=None, max_length=100)
    contact: str | None = Field(default=None, max_length=40)
    landmark: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: float | None = Field(default=None, ge=0)


class CoordinatorDecisionRequest(BaseModel):
    decision: DecisionType
    action_ids: list[str] | None = Field(
        default=None,
        description="Required when decision='edit'. Must be 3 valid IDs from playbook.json.",
    )
    note: str | None = Field(default=None, max_length=400)


class HelpRequestUpdate(BaseModel):
    status: HelpStatusType


class VolunteerAssignRequest(BaseModel):
    volunteer_id: str = Field(..., min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=300)


class VolunteerRegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    phone: str = Field(..., min_length=5, max_length=30)
    location: str = Field(..., min_length=1, max_length=64)
    skills: list[NeedType] = Field(..., min_length=1)
    consent: bool


class VolunteerTaskRespondRequest(BaseModel):
    action: Literal["accept", "decline", "resolve"]


ReportType = Literal[
    "water_logging",
    "no_water",
    "smoke",
    "extreme_heat",
    "earthquake",
    "cyclone",
    "landslide",
    "wildfire",
    "tsunami",
    "lightning",
    "cold_wave",
    "dust_storm",
]
CheckinStatusType = Literal["safe", "need_help"]


class CommunityReportCreate(BaseModel):
    is_simulated: bool = False
    location: str = Field(..., min_length=1, max_length=64)
    report_type: ReportType
    device_id: str = Field(..., min_length=3, max_length=80)
    client_report_id: str | None = Field(default=None, max_length=80)


class CommunityReportDecisionRequest(BaseModel):
    decision: Literal["verify", "dismiss"]


class SafeCheckinRequest(BaseModel):
    plan_id: int = Field(..., ge=1)
    location: str = Field(..., min_length=1, max_length=64)
    device_id: str = Field(..., min_length=3, max_length=80)
    status: CheckinStatusType


class PracticeResource(BaseModel):
    location: str = Field(min_length=1, max_length=64)
    kind: Literal["Water", "Shelter", "Cooling centre", "Supplies"]
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=160)
