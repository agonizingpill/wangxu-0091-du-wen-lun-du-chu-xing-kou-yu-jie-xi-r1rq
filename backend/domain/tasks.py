"""Interpret a queued question and commit its state and matched sailings together."""

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.alias_catalog import read_dictionary
from domain.schedule import eligible_sailings
from domain.travel_contracts import InquiryState
from domain.understanding import finalize, interpret


def run(conn, kind, payload):
    if kind != "interpret_ferry_question":
        raise DomainError(422, "未知的轮渡查询任务")
    row = conn.execute(
        """SELECT id,utterance,service_day,context_scope,previous_id,
                  explicit_departure,explicit_arrival,state,interpretation
           FROM ferry_inquiries WHERE id=%s FOR UPDATE""",
        (payload["inquiry"],),
    ).fetchone()
    if row is None or row["state"] != InquiryState.QUEUED:
        raise DomainError(409, "查询已经处理或已撤回")
    if row["previous_id"]:
        intent = conn.execute(
            "SELECT interpretation FROM ferry_inquiries WHERE id=%s", (row["previous_id"],)
        ).fetchone()["interpretation"]
    else:
        dictionary = read_dictionary(conn, row["context_scope"])
        intent = interpret(row["utterance"], row["service_day"], dictionary)
    intent = finalize(intent, row["explicit_departure"], row["explicit_arrival"])
    codes = [] if intent["clarifications"] else eligible_sailings(conn, intent)
    if intent["clarifications"]:
        state = InquiryState.CLARIFY
    else:
        state = InquiryState.READY if codes else InquiryState.NO_SAILING
    for rank, code in enumerate(codes, start=1):
        conn.execute(
            "INSERT INTO ferry_inquiry_matches(inquiry_id,sailing_code,rank) VALUES (%s,%s,%s)",
            (row["id"], code, rank),
        )
    conn.execute(
        "UPDATE ferry_inquiries SET state=%s,interpretation=%s WHERE id=%s",
        (state.value, Jsonb(intent), row["id"]),
    )
    return {"inquiry_id": row["id"], "state": state.value, "match_count": len(codes)}
