"""Input constraints shared by trip intake and the worker."""

from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AliasScope(StrEnum):
    SHARED = "shared"
    BAY = "bay"
    ISLAND = "island"


class Vehicle(StrEnum):
    WALK = "walk"
    BICYCLE = "bicycle"
    CAR = "car"


class InquiryState(StrEnum):
    QUEUED = "queued"
    CLARIFY = "clarify"
    READY = "ready"
    NO_SAILING = "no_sailing"


class TripQuestion(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    utterance: str = Field(min_length=2, max_length=200)
    service_day: date
    context_scope: Literal["bay", "island"] | None = None


class DockChoice(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    departure: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_-]{1,15}$")
    arrival: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_-]{1,15}$")
