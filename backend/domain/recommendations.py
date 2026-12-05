"""Group pending aliases into trial batches and score them on real utterances.

A batch holds at most two pending aliases. Every batch is "read back" on the
passenger utterances whose dock was already confirmed through resolve chains.
A single dock mistake disqualifies the whole batch. Surviving batches compete
only on how many follow-up calls the two desks (bay/island) still need.
"""

from itertools import combinations

from domain.alias_catalog import read_dictionary
from domain.understanding import interpret


def _dictionary_with(conn, scope, pending):
    """Approved dictionary for a scope plus a trial batch's pending aliases."""
    dictionary = read_dictionary(conn, scope)
    for alias in pending:
        if alias["scope"] in ("shared", scope):
            dictionary.setdefault(alias["alias_key"], ())
            dictionary[alias["alias_key"]] = tuple(
                sorted({*dictionary[alias["alias_key"]], alias["dock_code"]})
            )
    return dictionary


def _confirmed_utterances(conn, scope):
    """Latest clarified-then-resolved questions with the confirmed dock truth."""
    rows = conn.execute(
        """SELECT child.utterance, child.service_day AS service_day,
                  child.explicit_departure AS departure,
                  child.explicit_arrival AS arrival
           FROM ferry_inquiries child
           JOIN ferry_inquiries parent ON parent.id = child.previous_id
           WHERE parent.state = 'clarify'
             AND child.context_scope = %s
             AND (child.explicit_departure IS NOT NULL
                  OR child.explicit_arrival IS NOT NULL)
           ORDER BY child.id""",
        (scope,),
    )
    return [dict(row) for row in rows]


def _open_questions(intent, truth):
    """Follow-up calls still needed: unrecognized/ambiguous slots, then wrong docks."""
    calls = 0
    wrong = []
    for role, confirmed in (("departure", truth["departure"]),
                            ("arrival", truth["arrival"])):
        if not confirmed:
            continue
        slot = intent["docks"][role]
        candidates = slot["candidates"]
        if not candidates:
            # No dock word matched: the desk still must confirm, but no alias
            # actively pointed at the wrong dock, so this is a follow-up, not a
            # disqualifying misread.
            calls += 1
            continue
        if confirmed not in candidates:
            wrong.append({"role": role, "confirmed": confirmed, "candidates": candidates})
            continue
        if slot["selected"] is None:
            calls += 1
    return calls, wrong


def _evaluate(conn, scope, pending):
    """Read a batch over one desk's utterances; return follow-up calls or failure."""
    dictionary = _dictionary_with(conn, scope, pending)
    total_calls = 0
    for utterance in _confirmed_utterances(conn, scope):
        intent = interpret(utterance["utterance"], utterance["service_day"], dictionary)
        calls, wrong = _open_questions(intent, utterance)
        if wrong:
            return None, {"utterance": utterance["utterance"], "scope": scope, "mistakes": wrong}
        total_calls += calls
    return total_calls, None


def _baseline_calls(conn, scope):
    return _evaluate(conn, scope, [])[0] or 0


def _batches(pending, blocked_pairs):
    """Every one- or two-alias batch that the unique-active rule can publish."""
    by_key_scope = {}
    for alias in pending:
        by_key_scope.setdefault((alias["alias_key"], alias["scope"]), []).append(alias)
    # A (key, scope) is publishable only with a single pending entry and no
    # already-approved owner; rivals or an existing owner can never auto-publish.
    publishable = [
        options[0]
        for pair, options in by_key_scope.items()
        if len(options) == 1 and pair not in blocked_pairs
    ]
    publishable.sort(key=lambda alias: alias["id"])
    batches = [(alias,) for alias in publishable]
    # Same alias_key in different scopes is allowed (the index covers key+scope).
    batches.extend(tuple(pair) for pair in combinations(publishable, 2))
    return batches


def _dominates(left, right):
    """left needs no more calls on either desk and strictly fewer on one."""
    better_or_equal = (left["bay_calls"] <= right["bay_calls"]
                       and left["island_calls"] <= right["island_calls"])
    strictly_better = (left["bay_calls"] < right["bay_calls"]
                       or left["island_calls"] < right["island_calls"])
    return better_or_equal and strictly_better


def _batch_payload(batch):
    return [
        {
            "alias_id": alias["id"],
            "surface": alias["surface"],
            "alias_key": alias["alias_key"],
            "dock_code": alias["dock_code"],
            "scope": alias["scope"],
        }
        for alias in batch
    ]


def build_recommendation(conn) -> dict:
    pending = [
        dict(row) for row in conn.execute(
            """SELECT id,surface,alias_key,dock_code,scope
               FROM ferry_aliases WHERE state='pending' ORDER BY id"""
        )
    ]
    blocked_pairs = {
        (row["alias_key"], row["scope"])
        for row in conn.execute(
            "SELECT alias_key,scope FROM ferry_aliases WHERE state='approved'"
        )
    }
    baseline = {scope: _baseline_calls(conn, scope) for scope in ("bay", "island")}
    surviving, rejected = [], []
    for batch in _batches(pending, blocked_pairs):
        scores, failures = {}, []
        for scope in ("bay", "island"):
            calls, failure = _evaluate(conn, scope, batch)
            if failure is not None:
                failures.append(failure)
            else:
                scores[scope] = calls
        if failures:
            rejected.append({"batch": _batch_payload(batch), "reasons": failures})
        else:
            surviving.append({
                "batch": _batch_payload(batch),
                "bay_calls": scores["bay"],
                "island_calls": scores["island"],
            })

    kept = []
    for candidate in surviving:
        if any(_dominates(other, candidate) for other in surviving if other is not candidate):
            continue
        kept.append(candidate)
    kept.sort(key=lambda item: (item["bay_calls"], item["island_calls"],
                                len(item["batch"]),
                                tuple(alias["alias_id"] for alias in item["batch"])))

    chosen = kept[0] if kept else None
    if chosen is not None:
        rationale = (
            f"海湾追问 {chosen['bay_calls']} 句（基线 {baseline['bay']}），"
            f"岛区追问 {chosen['island_calls']} 句（基线 {baseline['island']}）；"
            "其余存活批次在两地追问数上至少被一组同时压过或持平且无优势。"
        )
    else:
        rationale = "没有可发布的待审词条，或所有候选批次都在乘客原话上指错码头。"
    return {
        "baseline_calls": baseline,
        "recommended": chosen,
        "rationale": rationale,
        "pareto_frontier": kept,
        "rejected_batches": rejected,
    }


def data_fingerprint(conn) -> str:
    alias_version = conn.execute(
        "SELECT max(changed_at) AS at, count(*) AS total FROM ferry_aliases"
    ).fetchone()
    inquiry_version = conn.execute(
        """SELECT max(created_at) AS at, count(*) AS total
           FROM ferry_inquiries WHERE previous_id IS NOT NULL"""
    ).fetchone()
    return (
        f"aliases:{alias_version['total']}@{alias_version['at'].isoformat() if alias_version['at'] else 0}"
        f"|inquiries:{inquiry_version['total']}@{inquiry_version['at'].isoformat() if inquiry_version['at'] else 0}"
    )
