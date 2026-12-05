"""Trial-read pending aliases on real utterances and publish the chosen batch."""

from fastapi import APIRouter, Depends
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain.alias_review import publish_batch
from domain.recommendations import build_recommendation, data_fingerprint

router = APIRouter(prefix="/alias-recommendations", tags=["Dock dictionary"])


class BatchPublish(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    alias_ids: list[int] = Field(min_length=1, max_length=2)
    reason: str = Field(min_length=2, max_length=120)
    fingerprint: str = Field(min_length=8, max_length=200)


@router.get("")
def recommend(user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        fingerprint = data_fingerprint(conn)
        snapshot = conn.execute(
            "SELECT fingerprint,payload FROM ferry_alias_recommendation_snapshots WHERE id=1",
        ).fetchone()
        if snapshot is not None and snapshot["fingerprint"] == fingerprint:
            result = dict(snapshot["payload"])
            result["cached"] = True
            result["fingerprint"] = fingerprint
            return result
        result = build_recommendation(conn)
        conn.execute(
            """INSERT INTO ferry_alias_recommendation_snapshots(id,fingerprint,payload)
               VALUES (1,%s,%s)
               ON CONFLICT (id) DO UPDATE SET fingerprint=EXCLUDED.fingerprint,
                                               payload=EXCLUDED.payload,
                                               created_at=now()""",
            (fingerprint, Jsonb(result)),
        )
    result["cached"] = False
    result["fingerprint"] = fingerprint
    return result


@router.post("/publish")
def publish(data: BatchPublish, user=Depends(allow("admin"))):
    with transaction() as conn:
        current = data_fingerprint(conn)
        if current != data.fingerprint:
            raise DomainError(
                409, "推荐依据的纠错记录或词表已变化，请重新获取推荐后再发布"
            )
        outcome = publish_batch(conn, data.alias_ids, data.reason, user["id"])
        conn.execute("DELETE FROM ferry_alias_recommendation_snapshots WHERE id=1")
        outcome["fingerprint"] = data_fingerprint(conn)
    return outcome
