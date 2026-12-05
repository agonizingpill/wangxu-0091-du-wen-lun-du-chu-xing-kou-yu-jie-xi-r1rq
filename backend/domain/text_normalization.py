"""Normalize the same input convention for alias proposals and search queries."""

import re
import unicodedata


def normalize(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"\s+", "", nfkc)


def valid_alias(text: str) -> str:
    key = normalize(text)
    if not 2 <= len(key) <= 30 or any(not char.isalnum() and char not in "-·" for char in key):
        raise ValueError("别名归一后须为 2–30 个文字、数字或连接字符")
    return key
