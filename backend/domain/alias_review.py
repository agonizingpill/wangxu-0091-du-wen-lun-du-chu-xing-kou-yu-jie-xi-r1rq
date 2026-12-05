"""Stage and review unpublished dock synonyms with one target per scope."""

from core.errors import DomainError
from domain.text_normalization import normalize, valid_alias


def propose(conn, surface: str, dock_code: str, scope: str, actor: int) -> dict:
    try:
        key = valid_alias(surface)
    except ValueError as exc:
        raise DomainError(422, str(exc)) from exc
    docks = list(conn.execute("SELECT code,label FROM ferry_docks"))
    if dock_code not in {dock["code"] for dock in docks}:
        raise DomainError(404, "码头代码不存在")
    if key in {normalize(dock["label"]) for dock in docks}:
        raise DomainError(409, "码头正式名称由航线目录保留")
    row = conn.execute(
        """INSERT INTO ferry_aliases(surface,alias_key,dock_code,scope,proposed_by)
           VALUES (%s,%s,%s,%s,%s) ON CONFLICT (alias_key,scope,dock_code) DO NOTHING
           RETURNING id,surface,dock_code,scope,state""",
        (surface, key, dock_code, scope, actor),
    ).fetchone()
    if row is None:
        raise DomainError(409, "该词条与码头、范围的组合已提交")
    return row


def review(conn, alias_id: int, decision: str, reason: str, actor: int) -> dict:
    row = conn.execute(
        "SELECT alias_key,scope,state FROM ferry_aliases WHERE id=%s FOR UPDATE",
        (alias_id,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "候选别名不存在")
    if row["state"] != "pending":
        raise DomainError(409, "该候选已经复核")
    if decision == "approved":
        lock_key = f'ferry-alias:{row["scope"]}:{row["alias_key"]}'
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (lock_key,))
        conflict = conn.execute(
            """SELECT dock_code FROM ferry_aliases
               WHERE alias_key=%s AND scope=%s AND state='approved'""",
            (row["alias_key"], row["scope"]),
        ).fetchone()
        if conflict:
            raise DomainError(409, f'同一范围的别名已绑定到码头 {conflict["dock_code"]}')
    return conn.execute(
        """UPDATE ferry_aliases SET state=%s, review_reason=%s, reviewed_by=%s
           WHERE id=%s RETURNING id,surface,dock_code,scope,state,review_reason""",
        (decision, reason, actor, alias_id),
    ).fetchone()
