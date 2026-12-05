"""Extract interpretable travel slots and preserve ambiguity as explicit choices."""

import re

from domain.alias_catalog import identify_docks
from domain.periods import parse_service_window
from domain.text_normalization import normalize
from domain.travel_contracts import Vehicle

_DIRECTION_PREFIX = re.compile(r"(出发到|到达|前往|从|由|到|去|往)$")
_DEPARTURE_MARKS = {"从", "由"}
_VEHICLES = {
    "不带自行车": Vehicle.WALK, "不带单车": Vehicle.WALK, "不带车": Vehicle.WALK,
    "不骑车": Vehicle.WALK, "不开车": Vehicle.WALK, "步行": Vehicle.WALK,
    "自行车": Vehicle.BICYCLE, "单车": Vehicle.BICYCLE, "骑车": Vehicle.BICYCLE,
    "小汽车": Vehicle.CAR, "汽车": Vehicle.CAR, "轿车": Vehicle.CAR, "小车": Vehicle.CAR,
    "开车": Vehicle.CAR,
}
_VEHICLE_PATTERN = re.compile("|".join(sorted(_VEHICLES, key=lambda word: (-len(word), word))))


def dock_slots(text: str, dictionary: dict[str, tuple[str, ...]]) -> dict[str, list[str]]:
    slots = {"departure": set(), "arrival": set()}
    unmarked = []
    last = 0
    for mention in identify_docks(text, dictionary):
        marker = _DIRECTION_PREFIX.search(text[last:mention.start])
        if marker is None:
            unmarked.append(mention.codes)
        else:
            slot = "departure" if marker[0] in _DEPARTURE_MARKS else "arrival"
            slots[slot].update(mention.codes)
        last = mention.end
    missing = [slot for slot, codes in slots.items() if not codes]
    roles = missing + ["arrival"] * max(0, len(unmarked) - len(missing))
    for role, codes in zip(roles, unmarked):
        slots[role].update(codes)
    return {slot: sorted(codes) for slot, codes in slots.items()}


def interpret(utterance, service_day, dictionary) -> dict:
    text = normalize(utterance)
    problems = []
    try:
        day, start, end = parse_service_window(text, service_day)
    except (ValueError, OverflowError) as exc:
        day, start, end = service_day, 0, 1440
        problems.append(str(exc))
    modes = {_VEHICLES[token[0]] for token in _VEHICLE_PATTERN.finditer(text)}
    if len(modes) > 1:
        problems.append("携带车辆描述互相冲突")
    candidates = dock_slots(text, dictionary)
    return {
        "day": day.isoformat(), "start_minute": start, "end_minute": end,
        "vehicle": next(iter(modes)).value if len(modes) == 1 else Vehicle.WALK.value,
        "input_issues": problems,
        "docks": {
            role: {"candidates": codes, "selected": codes[0] if len(codes) == 1 else None}
            for role, codes in candidates.items()
        },
    }


def finalize(interpretation: dict, departure: str | None, arrival: str | None) -> dict:
    issues = interpretation["input_issues"].copy()
    for role, chosen in (("departure", departure), ("arrival", arrival)):
        slot = interpretation["docks"][role]
        if chosen:
            slot["selected"] = chosen
        if slot["selected"] is None:
            direction = "出发" if role == "departure" else "到达"
            request = "存在多个候选，请选择" if slot["candidates"] else "未识别，请补充"
            issues.append(f"{direction}码头{request}")
    origin, destination = (interpretation["docks"][role]["selected"] for role in ("departure", "arrival"))
    if origin and origin == destination:
        issues.append("出发与到达码头相同，请重新提交路线")
    return {**interpretation, "clarifications": issues}
