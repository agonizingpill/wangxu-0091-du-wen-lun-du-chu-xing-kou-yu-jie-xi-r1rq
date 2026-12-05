"""Stage and review unpublished dock synonyms with one target per scope."""

from core.errors import DomainError
from domain.text_normalization import normalize, valid_alias


def _approve_locked(conn, row, reason: str, actor: int) -> dict:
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
        """UPDATE ferry_aliases SET state='approved', review_reason=%s, reviewed_by=%s
           WHERE id=%s RETURNING id,surface,dock_code,scope,state,review_reason""",
        (reason, actor, row["id"]),
    ).fetchone()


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
        return _approve_locked(conn, row, reason, actor)
    return conn.execute(
        """UPDATE ferry_aliases SET state=%s, review_reason=%s, reviewed_by=%s
           WHERE id=%s RETURNING id,surface,dock_code,scope,state,review_reason""",
        (decision, reason, actor, alias_id),
    ).fetchone()


def publish_batch(conn, alias_ids: list[int], reason: str, actor: int) -> dict:
    """Approve a recommended batch together; any conflict rolls the whole batch back."""
    if not 1 <= len(alias_ids) <= 2:
        raise DomainError(422, "每批最多发布两个待审词条")
    if len(set(alias_ids)) != len(alias_ids):
        raise DomainError(422, "同一词条在批次中重复")
    rows = conn.execute(
        "SELECT * FROM ferry_aliases WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
        (alias_ids,),
    ).fetchall()
    if len(rows) != len(alias_ids):
        raise DomainError(404, "批次中存在不存在的候选词条")
    if any(row["state"] != "pending" for row in rows):
        raise DomainError(409, "批次中存在已经复核的词条，请重新获取推荐")
    keys = [(row["alias_key"], row["scope"]) for row in rows]
    if len(set(keys)) != len(keys):
        raise DomainError(409, "批次内存在同一范围的重复别名，无法同时生效")
    published = [_approve_locked(conn, row, reason, actor) for row in rows]
    return {"published": published, "count": len(published)}
