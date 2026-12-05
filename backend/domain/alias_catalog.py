"""Publish dictionary entries by route context and extract longest dock spans."""

from collections import defaultdict
from dataclasses import dataclass
import re

from domain.text_normalization import normalize


@dataclass(frozen=True)
class DockMention:
    text: str
    start: int
    end: int
    codes: tuple[str, ...]


def read_dictionary(conn, scope: str | None) -> dict[str, tuple[str, ...]]:
    entries = defaultdict(set)
    aliases = conn.execute(
        """SELECT alias_key, dock_code, scope FROM ferry_aliases WHERE state='approved'
           AND (%s::text IS NULL OR scope='shared' OR scope=%s)""",
        (scope, scope),
    )
    for alias in aliases:
        entries[alias["alias_key"]].add(alias["dock_code"])
    for dock in conn.execute("SELECT code,label FROM ferry_docks"):
        entries[normalize(dock["label"])] = {dock["code"]}
    return {key: tuple(sorted(codes)) for key, codes in entries.items()}


def identify_docks(text: str, dictionary: dict[str, tuple[str, ...]]) -> list[DockMention]:
    if not dictionary:
        return []
    keys = sorted(dictionary, key=lambda key: (-len(key), key))
    pattern = re.compile("|".join(map(re.escape, keys)))
    return [
        DockMention(span[0], span.start(), span.end(), dictionary[span[0]])
        for span in pattern.finditer(text)
    ]
