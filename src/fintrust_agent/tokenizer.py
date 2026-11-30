"""Deterministic multilingual lexical tokenization, without external models."""

from __future__ import annotations

import re
import unicodedata

_TOKEN_RE = re.compile(r"[a-z]+[a-z0-9_]*|\d+(?:\.\d+)?%?|[\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """Tokenize English/numbers and emit CJK unigrams plus adjacent bigrams.

    CJK bigrams improve phrase matching while unigrams provide graceful fallback.
    This is a lexical tokenizer, not a language model or semantic encoder.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    normalized = unicodedata.normalize("NFKC", text).lower()
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(normalized):
        value = match.group(0)
        if re.fullmatch(r"[\u4e00-\u9fff]+", value):
            tokens.extend(value)
            tokens.extend(value[i : i + 2] for i in range(len(value) - 1))
        else:
            tokens.append(value)
    return tokens


def query_tokens(text: str) -> list[str]:
    """Return distinct content tokens for transparent coverage heuristics.

    Common interrogative/phrasing words are removed. CJK single characters are
    omitted here (but retained by :func:`tokenize`) to reduce coverage noise.
    """
    normalized = unicodedata.normalize("NFKC", text).lower()
    normalized = re.sub(
        r"请问|根据|按照|截至|是什么|是多少|多少|什么|如何|分别|计算|比较|情况|信息|数据|当前|"
        r"请|的|了|吗|呢|在|中|为|是|有|和|与|及|并|从|到|年|度|？|\?",
        " ",
        normalized,
    )
    normalized = re.sub(
        r"\b(the|a|an|what|whats|is|are|was|were|please|according|to|of|for|in|and|or|"
        r"calculate|compare|how|much|many)\b",
        " ",
        normalized,
    )
    result: list[str] = []
    for token in tokenize(normalized):
        if re.fullmatch(r"[\u4e00-\u9fff]", token):
            continue
        if token not in result:
            result.append(token)
    return result
