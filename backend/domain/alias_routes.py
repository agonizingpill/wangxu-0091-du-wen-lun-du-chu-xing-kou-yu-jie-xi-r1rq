"""Dock dictionary listing, staging and administrative review endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain.alias_review import propose, review
from domain.travel_contracts import AliasScope

router = APIRouter(prefix="/aliases", tags=["Dock dictionary"])


class AliasProposal(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    surface: str = Field(min_length=2, max_length=30)
    dock_code: str = Field(pattern=r"^[A-Z][A-Z0-9_-]{1,15}$")
    scope: AliasScope


class AliasReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=2, max_length=120)


@router.get("")
def aliases(
    state: Literal["pending", "approved", "rejected"] = "approved",
    user=Depends(allow()),
):
    if state != "approved" and user["role"] == "viewer":
        raise DomainError(403, "待复核和驳回的候选词条仅对运营与管理员开放")
    with transaction() as conn:
        rows = conn.execute(
            """SELECT a.id,a.surface,a.scope,a.state,a.dock_code,d.label AS dock
               FROM ferry_aliases a JOIN ferry_docks d ON d.code=a.dock_code
               WHERE a.state=%s ORDER BY a.alias_key,a.scope LIMIT 100""",
            (state,),
        ).fetchall()
    return {"aliases": rows}


@router.post("", status_code=201)
def stage_alias(data: AliasProposal, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return propose(conn, data.surface, data.dock_code, data.scope.value, user["id"])


@router.post("/{alias_id}/review")
def decide_alias(alias_id: int, data: AliasReview, user=Depends(allow("admin"))):
    with transaction() as conn:
        return review(conn, alias_id, data.decision, data.reason, user["id"])
