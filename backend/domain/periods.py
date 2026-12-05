"""Turn local calendar phrases and clock expressions into half-open windows."""

from datetime import date, timedelta
import re

_DAY_WORDS = {"今天": 0, "今晚": 0, "今早": 0, "明天": 1, "明早": 1, "明晚": 1, "后天": 2}
_PERIODS = {
    "凌晨": (0, 360),
    "上午": (360, 720),
    "早上": (360, 720),
    "今早": (360, 720),
    "明早": (360, 720),
    "中午": (660, 780),
    "下午": (720, 1080),
    "晚上": (1080, 1440),
    "今晚": (1080, 1440),
    "明晚": (1080, 1440),
}
_CLOCK = re.compile(
    r"(?<![0-9])(?P<hour>[0-9]{1,2}|[零一二两三四五六七八九十]{1,3})"
    r"(?:[:点时](?P<minute>[0-9]{1,2}分?|半)?)(?P<qualifier>之前|以前|之后|以后|前|后)?"
)
_NUMBERS = dict(zip("零一二三四五六七八九", range(10))) | {"两": 2}


def clock_hour(word: str) -> int:
    if word.isascii():
        return int(word)
    left, ten, right = word.partition("十")
    if not ten:
        return _NUMBERS.get(word, -1)
    tens = _NUMBERS.get(left, 0) if left else 1
    units = _NUMBERS.get(right, -100) if right else 0
    return 10 * tens + units


def parse_service_window(text: str, service_day: date) -> tuple[date, int, int]:
    offsets = {_DAY_WORDS[word] for word in _DAY_WORDS if word in text}
    distinct_windows = {_PERIODS[word] for word in _PERIODS if word in text}
    if len(offsets) > 1:
        raise ValueError("同一查询包含互相冲突的出行日期")
    if len(distinct_windows) > 1:
        raise ValueError("同一查询包含互相冲突的出行时段")
    day = service_day + timedelta(days=next(iter(offsets), 0))
    start, end = next(iter(distinct_windows), (0, 1440))
    clocks = list(_CLOCK.finditer(text))
    if len(clocks) > 1:
        raise ValueError("请提供一个明确的时间点或单个前后边界")
    if not clocks:
        return day, start, end
    clock = clocks[0]
    hour = clock_hour(clock["hour"])
    given_minute = clock["minute"]
    minute = 30 if given_minute == "半" else int((given_minute or "0").rstrip("分"))
    if hour < 0 or hour > 23 or minute > 59:
        raise ValueError("出发钟点超出 00:00–23:59")
    if 0 < hour < 12 and start >= 660 and hour * 60 + minute < start:
        hour += 12
    point = hour * 60 + minute
    qualifier = clock["qualifier"] or ""
    if qualifier.endswith("后"):
        start = max(start, point)
    elif qualifier.endswith("前"):
        end = min(end, point)
    else:
        start, end = max(start, point), min(end, point + 1)
    if start >= end:
        raise ValueError("所填钟点和口语时段不相交")
    return day, start, end
