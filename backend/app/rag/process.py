"""Find explicit numbered procedures and their original sources in stored documents."""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SEARCH_LANGUAGE, STATUS_READY, Chunk, Document
from app.rag.chunk_text import join_chunks

_PROCESS_NOUN = r"(?:process|procedure|steps|stages)"
_SUBJECT = r"[^?!.\n]{1,80}?"
_PROCESS_QUESTION = re.compile(
    rf"^\s*(?:(?:what (?:is|are)|describe|outline|list|explain)\s+"
    rf"(?:the\s+)?(?:(?:steps|stages)\s+(?:in|of)\s+(?:the\s+)?)?"
    rf"(?P<subject>{_SUBJECT})\s+{_PROCESS_NOUN}|"
    rf"how (?:does|do) (?:the\s+)?(?P<how_subject>{_SUBJECT})(?:\s+{_PROCESS_NOUN})?\s+work)"
    r"\s*[?.!]?\s*$",
    re.IGNORECASE,
)
_STEP = re.compile(r"^\s*(\d{1,2})[.)][ \t]+(\S.*)$")
_MAX_HEADING_CANDIDATES = 12
_MAX_SECTION_CHUNKS = 6


def _heading_pattern(question: str) -> tuple[str, str] | None:
    match = _PROCESS_QUESTION.fullmatch(question)
    if not match:
        return None
    subject = " ".join((match["subject"] or match["how_subject"]).split())
    if not re.fullmatch(r"[^\W_]+(?:[ -][^\W_]+){0,7}", subject):
        return None
    literal = r"[ \t]+".join(map(re.escape, subject.split()))
    pattern = rf"(^|\n)[ \t]*(how[ \t]+{literal}[ \t]+works?|{literal}[ \t]+{_PROCESS_NOUN})[ \t]*:?[ \t]*(\n|$)"
    return subject, pattern


def _steps(text: str, start: int) -> list[tuple[str, int, int]]:
    """Read consecutive numbered items, stopping at prose or a new section."""
    lines = list(re.finditer(r"[^\r\n]+", text[start:]))
    result = []
    part_index = 0
    for index, line in enumerate(lines[:4]):
        if step := _STEP.fullmatch(line[0]):
            if int(step[1]) != 1:
                return []
            part_index = index
            break
        if line[0].strip() and not line[0].rstrip().endswith((".", "!", ":")):
            return []
    else:
        return []

    lines = lines[part_index:]
    index = 0
    while index < len(lines):
        line = lines[index]
        step = _STEP.fullmatch(line[0])
        if not step or int(step[1]) != len(result) + 1:
            break
        parts = [step[2].strip()]
        end = line.end()
        index += 1
        while index < len(lines):
            following = lines[index]
            value = following[0].strip()
            # PDF line wraps are contiguous and commonly continue in lower case.
            if not value or following.start() - end != 1 or not value[0].islower():
                break
            if parts[-1].endswith((".", "!", "?", ":")):
                break
            parts.append(value)
            end = following.end()
            index += 1
        result.append((" ".join(parts), start + line.start(), start + end))
        while index < len(lines) and not lines[index][0].strip():
            index += 1
    return result


def find_process(
    db: Session, question: str, query_vector: list[float], user_id: int, document_ids: list[int] | None,
) -> tuple[list[tuple[str, list[int]]], list[tuple[Chunk, str, float]]] | None:
    """Return an unambiguous process and the chunks supporting each numbered item."""
    heading = _heading_pattern(question)
    if heading is None:
        return None
    subject, pattern = heading
    distance = Chunk.embedding.cosine_distance(query_vector)
    scoped = (
        select(Chunk, Document.filename, distance.label("distance"))
        .join(Document)
        .where(Document.user_id == user_id, Document.status == STATUS_READY)
    )
    if document_ids:
        scoped = scoped.where(Chunk.document_id.in_(document_ids))
    search = func.to_tsvector(SEARCH_LANGUAGE, Chunk.content)
    headings = db.execute(
        scoped.where(
            search.bool_op("@@")(func.plainto_tsquery(SEARCH_LANGUAGE, subject)),
            Chunk.content.bool_op("~*")(pattern),
        ).order_by(Chunk.document_id, Chunk.chunk_index).limit(_MAX_HEADING_CANDIDATES)
    ).all()

    candidates = {}
    for first, filename, _ in headings:
        window = db.execute(
            scoped.where(
                Chunk.document_id == first.document_id,
                Chunk.page == first.page,
                Chunk.chunk_index.between(first.chunk_index, first.chunk_index + _MAX_SECTION_CHUNKS - 1),
            ).order_by(Chunk.chunk_index)
        ).all()
        chunks = [row[0] for row in window]
        section, starts = join_chunks(chunks)
        match = re.search(pattern, section, re.IGNORECASE)
        if not match:
            continue
        steps = _steps(section, match.end())
        if len(steps) < 2:
            continue
        sources = []
        numbers = {}
        entries = []
        for value, start, end in steps:
            overlapping = [
                (row, offset) for row, offset in zip(window, starts)
                if offset < end and offset + len(row[0].content) > start
            ]
            covering = next(
                (row for row, offset in overlapping if offset <= start and offset + len(row[0].content) >= end),
                None,
            )
            citations = []
            for chunk, _, dist in [covering] if covering is not None else [row for row, _ in overlapping]:
                if chunk.id not in numbers:
                    numbers[chunk.id] = len(sources) + 1
                    sources.append((chunk, filename, 1.0 - float(dist)))
                citations.append(numbers[chunk.id])
            entries.append((value, citations))
        candidates.setdefault(tuple(value for value, _ in entries), (entries, sources))
        if len(candidates) > 1:
            return None  # Leave conflicting procedures to the normal evidence-aware answer path.
    return next(iter(candidates.values()), None)
