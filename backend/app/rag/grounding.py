"""Basic citation, number, and identifier checks for generated answers."""

import re
from collections.abc import Sequence
from unicodedata import normalize

_CITATION = re.compile(r"(?:\[|【)\s*source\s+(\d+)\s*(?:\]|】)", re.IGNORECASE)
_NUMBER = re.compile(r"(?<!\w)\d+(?:[.,:/-]\d+)*(?!\w)")
_IDENTIFIER = re.compile(r"\b(?:[a-z][a-z0-9]{0,15}[-‐‑–]\d+|[a-z]{1,8}\d+)[a-z0-9]*\b", re.IGNORECASE)
_DASHES = str.maketrans("‐‑–", "---")
_CITED_END = re.compile(r"((?:\[|【)\s*(?i:source)\s+\d+\s*(?:\]|】)[.!?]?)\s+(?=[A-Z]|\d+[.)]\s|[-•]\s)")
_GROUPED_INTEGER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")


def _identifiers(text: str) -> set[str]:
    return {match.translate(_DASHES).casefold() for match in _IDENTIFIER.findall(text)}


def _numbers(text: str) -> set[str]:
    return {
        match.replace(",", "") if _GROUPED_INTEGER.fullmatch(match) else match
        for match in _NUMBER.findall(text)
    }


def checked_answer(answer: str, sources: Sequence[str], refusal: str) -> str | None:
    """Validate each cited answer block against the supplied passages."""
    answer = normalize("NFKC", answer).strip()
    if answer.casefold().rstrip(".") == refusal.casefold().rstrip("."):
        return refusal
    if not answer:
        return None

    # Validate separately cited statements independently, even in a single paragraph.
    blocks = _CITED_END.sub(r"\1\n\n", answer)
    for block in re.split(r"\n\s*\n", blocks):
        ids = [int(n) for n in _CITATION.findall(block)]
        if not ids or any(i < 1 or i > len(sources) for i in ids):
            return None
        claims = _CITATION.sub("", block)
        evidence = normalize("NFKC", "\n".join(sources[i - 1] for i in ids))
        if not _numbers(claims) <= _numbers(evidence):
            return None
        if not _identifiers(claims) <= _identifiers(evidence):
            return None
    return _CITATION.sub(lambda m: f"[Source {int(m[1])}]", answer)
