"""Persist original questions, follow-up choices, and their ranked results."""

from core.errors import DomainError
from core.jobs import enqueue
from domain.network import SAILING_DOCKS, SAILING_FIELDS
from domain.travel_contracts import InquiryState


def create(conn, *, utterance, service_day, context_scope, actor, previous=None,
           departure=None, arrival=None):
    row = conn.execute(
        """INSERT INTO ferry_inquiries(utterance,service_day,context_scope,requested_by,
                                      previous_id,explicit_departure,explicit_arrival)
           VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id,state""",
        (utterance, service_day, context_scope, actor, previous, departure, arrival),
    ).fetchone()
    return {**row, "job": enqueue(conn, "interpret_ferry_question", {"inquiry": row["id"]})}


def resolve(conn, previous_id, departure, arrival, actor):
    original = conn.execute(
        """SELECT id,utterance,service_day,context_scope,state,interpretation
           FROM ferry_inquiries WHERE id=%s""",
        (previous_id,),
    ).fetchone()
    if original is None:
        raise DomainError(404, "原查询不存在")
    if original["state"] != InquiryState.CLARIFY:
        raise DomainError(409, "只有待澄清查询接受补充码头")
    if not departure and not arrival:
        raise DomainError(422, "请至少补充一个码头")
    if original["interpretation"]["input_issues"]:
        raise DomainError(409, "先用新查询修正出行日期、钟点或车辆描述")
    for role, chosen in (("departure", departure), ("arrival", arrival)):
        if chosen is None:
            continue
        slot = original["interpretation"]["docks"][role]
        if slot["candidates"] and chosen not in slot["candidates"]:
            raise DomainError(409, "所选码头不在该查询的候选中")
        if not conn.execute("SELECT 1 FROM ferry_docks WHERE code=%s", (chosen,)).fetchone():
            raise DomainError(404, "所选码头不存在")
    return create(
        conn, utterance=original["utterance"], service_day=original["service_day"],
        context_scope=original["context_scope"], actor=actor, previous=previous_id,
        departure=departure, arrival=arrival,
    )


def inquiry_detail(conn, inquiry_id):
    inquiry = conn.execute(
        """SELECT id,previous_id,utterance,service_day,context_scope,state,interpretation,created_at
           FROM ferry_inquiries WHERE id=%s""",
        (inquiry_id,),
    ).fetchone()
    if inquiry is None:
        raise DomainError(404, "查询不存在")
    if inquiry["state"] == InquiryState.QUEUED:
        return {"inquiry": inquiry, "matches": []}
    matches = conn.execute(
        f"""SELECT m.rank,{SAILING_FIELDS} FROM ferry_inquiry_matches m
            JOIN ferry_sailings s ON s.code=m.sailing_code {SAILING_DOCKS}
            WHERE m.inquiry_id=%s ORDER BY m.rank""",
        (inquiry_id,),
    ).fetchall()
    return {"inquiry": inquiry, "matches": matches}
