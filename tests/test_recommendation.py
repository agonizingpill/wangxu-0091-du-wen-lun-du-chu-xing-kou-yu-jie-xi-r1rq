"""Offline checks for the alias trial-recommendation engine (no Postgres/Redis)."""

import sys
from datetime import date, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from core.errors import DomainError  # noqa: E402
from domain import recommendations as rec  # noqa: E402
from domain.alias_review import publish_batch  # noqa: E402
from domain.understanding import interpret  # noqa: E402


class FakeResult(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return list(self)


class FakeConn:
    """Minimal stand-in for the psycopg dict-row connection used by the engine."""

    def __init__(self, aliases, docks, utterances):
        self.aliases = aliases
        self.docks = docks
        self.utterances = utterances
        self.advisory_locks = []
        # key=(alias_key, scope) -> conflicting approved dock_code
        self.conflict_for = {}
        self.alias_version = datetime(2026, 12, 5, 8, 0, 0)
        self.inquiry_version = datetime(2026, 12, 5, 7, 30, 0)

    def execute(self, sql, params=None):
        compact = " ".join(sql.split())
        if "max(changed_at)" in compact:
            return FakeResult([{"at": self.alias_version, "total": len(self.aliases)}])
        if "max(created_at)" in compact:
            return FakeResult([{"at": self.inquiry_version, "total": len(self.utterances)}])
        if "FROM ferry_aliases WHERE state='pending'" in compact:
            return FakeResult([dict(a) for a in self.aliases if a["state"] == "pending"])
        if "JOIN ferry_inquiries parent" in compact:
            scope = params[0]
            return FakeResult([dict(u) for u in self.utterances if u.get("scope") == scope])
        if "pg_advisory_xact_lock" in compact:
            self.advisory_locks.append(params[0])
            return FakeResult()
        if compact.startswith("SELECT * FROM ferry_aliases"):
            return FakeResult([dict(a) for a in self.aliases if a["id"] in params[0]])
        if "WHERE alias_key=%s AND scope=%s AND state='approved'" in compact:
            dock = self.conflict_for.get((params[0], params[1]))
            return FakeResult([{"dock_code": dock}] if dock else [])
        if "FROM ferry_aliases" in compact and "state='approved'" in compact:
            rows = [dict(a) for a in self.aliases if a["state"] == "approved"]
            if params and params[0] is not None:  # read_dictionary(scope)
                rows = [a for a in rows if a["scope"] in ("shared", params[0])]
            return FakeResult(rows)
        if "FROM ferry_docks" in compact:
            return FakeResult([dict(d) for d in self.docks])
        if compact.startswith("UPDATE ferry_aliases"):
            target = next(a for a in self.aliases if a["id"] == params[2])
            target["state"] = params[0]
            target["review_reason"] = params[1]
            target["reviewed_by"] = params[3]
            return FakeResult([dict(target)])
        raise AssertionError(f"unexpected SQL: {compact[:80]}")


def dock_row(code, label):
    return {"code": code, "label": label}


def alias(aid, surface, key, dock, scope, state="pending"):
    return {
        "id": aid, "surface": surface, "alias_key": key, "dock_code": dock,
        "scope": scope, "state": state,
    }


def utterance(text, departure=None, arrival=None, scope=None):
    return {
        "utterance": text, "service_day": date(2026, 12, 3),
        "departure": departure, "arrival": arrival, "scope": scope,
    }


def make_conn():
    docks = [
        dock_row("SOUTH", "南湾渡口"),
        dock_row("STONE_E", "石港东码头"),
        dock_row("STONE_I", "石港岛码头"),
        dock_row("WEST", "白汐客运码头"),
    ]
    aliases = [
        alias(1, "南渡", "南渡", "SOUTH", "shared"),
        alias(2, "石东港", "石东港", "STONE_E", "bay"),
        alias(3, "石港岛口", "石港岛口", "STONE_I", "island"),
        # "老渡口" appears in a confirmed bay utterance but binds to the wrong dock.
        alias(4, "老渡口", "老渡口", "WEST", "bay"),
        alias(5, "石港", "石港", "STONE_E", "bay", state="approved"),
        alias(6, "石港", "石港", "STONE_I", "island", state="approved"),
    ]
    utterances = [
        utterance("从南渡去老渡口", departure="SOUTH", arrival="STONE_E", scope="bay"),
        utterance("石港岛口到南渡", departure="STONE_I", arrival="SOUTH", scope="island"),
    ]
    return FakeConn(aliases, docks, utterances)


def test_wrong_dock_batch_is_rejected():
    conn = make_conn()
    result = rec.build_recommendation(conn)
    rejected_ids = {
        aid for item in result["rejected_batches"]
        for aid in (a["alias_id"] for a in item["batch"])
    }
    # Any batch containing alias 4 ("错口" -> WEST) misreads a confirmed utterance.
    assert 4 in rejected_ids
    for item in result["pareto_frontier"]:
        assert 4 not in [a["alias_id"] for a in item["batch"]]


def test_pareto_choice_minimizes_two_desk_calls():
    conn = make_conn()
    result = rec.build_recommendation(conn)
    chosen = result["recommended"]
    assert chosen is not None and len(chosen["batch"]) <= 2
    for other in result["pareto_frontier"]:
        if other is not chosen:
            assert not rec._dominates(other, chosen)
    ordered = sorted(
        result["pareto_frontier"],
        key=lambda item: (item["bay_calls"], item["island_calls"]),
    )
    assert (chosen["bay_calls"], chosen["island_calls"]) == (
        ordered[0]["bay_calls"], ordered[0]["island_calls"],
    )


def test_trial_dictionary_resolves_confirmed_truth():
    conn = make_conn()
    pending = [a for a in conn.aliases if a["id"] in (1, 2) and a["state"] == "pending"]
    dictionary = rec._dictionary_with(conn, "bay", pending)
    intent = interpret("从南渡去石东港", date(2026, 12, 3), dictionary)
    assert intent["docks"]["departure"]["selected"] == "SOUTH"
    assert intent["docks"]["arrival"]["selected"] == "STONE_E"
    calls, wrong = rec._open_questions(intent, {"departure": "SOUTH", "arrival": "STONE_E"})
    assert calls == 0 and wrong == []


def test_ambiguous_slot_costs_one_follow_up():
    # Same key resolvable to two docks in one desk: ambiguous, needs one call.
    dictionary = {
        "南渡": ("SOUTH", "WEST"),
        "石港东": ("STONE_E",),
    }
    intent = interpret("从南渡去石港东", date(2026, 12, 3), dictionary)
    calls, wrong = rec._open_questions(
        intent, {"departure": "SOUTH", "arrival": "STONE_E"}
    )
    assert calls == 1 and wrong == []


def test_unrecognized_word_costs_follow_up_not_rejection():
    dictionary = {"石港东": ("STONE_E",)}
    intent = interpret("从老渡口去石港东", date(2026, 12, 3), dictionary)
    calls, wrong = rec._open_questions(
        intent, {"departure": "SOUTH", "arrival": "STONE_E"}
    )
    assert calls == 1 and wrong == []


def test_wrong_dock_candidate_disqualifies():
    dictionary = {"老渡口": ("WEST",), "南渡": ("SOUTH",)}
    intent = interpret("从南渡去老渡口", date(2026, 12, 3), dictionary)
    calls, wrong = rec._open_questions(
        intent, {"departure": "SOUTH", "arrival": "STONE_E"}
    )
    assert calls == 0
    assert len(wrong) == 1 and wrong[0]["role"] == "arrival"


def test_publish_batch_conflict_rolls_back():
    conn = make_conn()
    conn.aliases.append(alias(7, "石港", "石港", "WEST", "bay"))
    conn.conflict_for[("石港", "bay")] = "STONE_E"
    try:
        publish_batch(conn, [7], "冲突批次应整体失败", actor=9)
    except DomainError as exc:
        assert exc.status == 409
    else:  # pragma: no cover - defensive
        raise AssertionError("conflicting batch must not publish")
    assert next(a for a in conn.aliases if a["id"] == 7)["state"] == "pending"


def test_publish_batch_size_limit():
    conn = make_conn()
    for bad in ([], [1, 2, 3]):
        try:
            publish_batch(conn, bad, "数量非法", actor=9)
        except DomainError as exc:
            assert exc.status == 422
        else:  # pragma: no cover
            raise AssertionError("batch size must be limited to two aliases")


def test_fingerprint_changes_with_alias_and_inquiry_versions():
    conn = make_conn()
    first = rec.data_fingerprint(conn)
    conn.alias_version = datetime(2026, 12, 5, 9, 30, 0)
    second = rec.data_fingerprint(conn)
    conn.inquiry_version = datetime(2026, 12, 5, 10, 0, 0)
    third = rec.data_fingerprint(conn)
    assert first != second != third


def test_batches_allow_same_key_across_scopes_but_drop_rivals():
    pending = [
        alias(1, "石港", "石港", "STONE_E", "bay"),
        alias(2, "石港", "石港", "STONE_I", "island"),
        alias(3, "石港", "石港", "WEST", "bay"),  # rival of id1 for same key+scope
    ]
    batches = rec._batches(pending, blocked_pairs=set())
    id_batches = [tuple(a["id"] for a in batch) for batch in batches]
    flat = {aid for batch in id_batches for aid in batch}
    # The contested key+scope pair (ids 1 and 3) yields no publishable winner.
    assert 1 not in flat and 3 not in flat
    # The island-scoped entry is still usable on its own.
    assert (2,) in id_batches
    # No batch exceeds two aliases.
    assert all(len(batch) <= 2 for batch in id_batches)


def test_batches_block_pending_colliding_with_approved_owner():
    pending = [
        alias(1, "石港", "石港", "WEST", "bay"),  # approved owner already exists
        alias(2, "南渡", "南渡", "SOUTH", "shared"),
    ]
    blocked = {("石港", "bay")}
    id_batches = [
        tuple(a["id"] for a in batch)
        for batch in rec._batches(pending, blocked)
    ]
    flat = {aid for batch in id_batches for aid in batch}
    assert 1 not in flat
    assert 2 in flat


def test_full_recommendation_excludes_approved_collisions():
    conn = make_conn()
    # Seed already has approved 石港 in bay/island; add a colliding pending entry.
    conn.aliases.append(alias(8, "石港", "石港", "WEST", "bay"))
    result = rec.build_recommendation(conn)
    for group in result["pareto_frontier"]:
        assert 8 not in [a["alias_id"] for a in group["batch"]]
    for group in result["rejected_batches"]:
        assert 8 not in [a["alias_id"] for a in group["batch"]]


def main():
    tests = [value for name, value in sorted(globals().items())
             if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print(f"\n{len(tests)} checks passed")


if __name__ == "__main__":
    main()
