"""Recognize project-title questions and read titles from a document's Projects section."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from itertools import groupby
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models import STATUS_READY, Chunk, Document

_PROJECT_HEADING = r"(^|\n)[ \t]*((selected|academic|personal|technical|software|featured) )?projects[ \t]*:?[ \t]*(\r?\n|$)"
_SECTION_END = re.compile(
    r"^[ \t]*(?:education|experience|work experience|professional experience|internships|"
    r"(?:technical )?skills|leadership[^\n]*|extracurricular[^\n]*|awards(?: & honors)?|"
    r"certifications|publications|achievements|interests|volunteer(?:ing| experience)?|references)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DATE = rf"(?:(?:{_MONTH}\.?[ \t]+|(?:0?[1-9]|1[0-2])/)?(?:19|20)[0-9]{{2}})"
_DATE_RANGE = rf"{_DATE}[ \t]*(?:[-–—]|to)[ \t]*(?:{_DATE}|present|current|ongoing)"
_TITLE_PREFIX = re.compile(r"^[ \t]*(?:\|[ \t]*|[-–—•\x7f][ \t]+)?")
_DATE_SUFFIX = re.compile(rf"(?<!\S){_DATE_RANGE}[ \t]*$", re.IGNORECASE)
_DATE_ONLY = re.compile(rf"(?:{_DATE}|{_MONTH}\.?)", re.IGNORECASE)
_LINK_SUFFIX = re.compile(
    rf"(?:(?P<separator>[ \t]*[|—–-][ \t]*)|[ \t]+)(?:GitHub|GitLab|Source Code|Live Demo)"
    rf"(?:[ \t]+(?:{_DATE_RANGE}|{_DATE}))?[ \t]*$",
    re.IGNORECASE,
)
_TECH_LINE = re.compile(
    r"^[ \t]*(?:[-–—•\x7f][ \t]*)?(?:Tech Stack|Technologies(?:[ \t]*/[ \t]*Tools Used)?)[ \t]*:",
    re.IGNORECASE,
)
_TECH_ITEM = r"[A-Za-z0-9][A-Za-z0-9+#./ &()_-]{0,39}"
_INLINE_STACK = re.compile(rf"(?:{_TECH_ITEM},[ \t]*)+{_TECH_ITEM}")
_ENTRY_BULLET = re.compile(r"^[-–—•*\x7f][ \t]+")
_ROLE_LINE = re.compile(r"(?:role[ \t]*:.*|lead developer|individual project|team project|team lead)", re.IGNORECASE)
_INTENT_WORDS = {"list", "name", "names", "show", "tell", "give", "what", "which", "title", "titles"}
_LIST_WORDS = _INTENT_WORDS | {
    "a", "all", "an", "are", "can", "could", "cv", "document", "file", "here", "in", "included", "is",
    "listed", "me", "mentioned", "my", "of", "on", "pdf", "please", "project", "projects", "resume",
    "résumé", "the", "these", "this", "to", "were", "would", "you",
}
_MAX_CHUNKS = 512


_COUNT_WORDS = _LIST_WORDS | {"count", "does", "how", "many", "no", "number", "there", "total"}


def project_question(question: str) -> Literal["count", "list"] | None:
    words = set(re.findall(r"[^\W_]+", question.casefold()))
    if not words & {"project", "projects"}:
        return None
    count = (
        {"how", "many"} <= words
        or bool(words & {"count", "number", "total"})
        or bool(re.search(r"\bno[.]?\s+of\b", question, re.IGNORECASE))
    )
    if count and words <= _COUNT_WORDS:
        return "count"
    if words & _INTENT_WORDS and words <= _LIST_WORDS:
        return "list"
    return None


def _join_chunks(chunks: list[Chunk]) -> tuple[str, list[int]]:
    """Rebuild the document in order, dropping the splitter's repeated suffixes."""
    text = ""
    starts = []
    previous = None
    for chunk in chunks:
        overlap = 0
        if previous is not None and previous.page == chunk.page and previous.chunk_index + 1 == chunk.chunk_index:
            for size in range(min(len(previous.content), len(chunk.content)), 15, -1):
                if previous.content.endswith(chunk.content[:size]):
                    overlap = size
                    break
        if text and not overlap:
            text += "\n"
        starts.append(len(text) - overlap)
        text += chunk.content[overlap:]
        previous = chunk
    return text, starts


def _title_spans(section: str) -> Iterator[tuple[str | None, int, int]]:
    """Return titles and heading-like lines that the parser cannot verify."""
    lines = list(re.finditer(r"[^\r\n]+", section))
    for index, line in enumerate(lines):
        raw = line[0]
        prefix = _TITLE_PREFIX.match(raw).end()
        value = raw[prefix:].rstrip()
        if not value or _DATE_ONLY.fullmatch(value) or _TECH_LINE.match(raw) or _ROLE_LINE.fullmatch(value):
            continue

        following = lines[index + 1][0].strip() if index + 1 < len(lines) else ""
        date = _DATE_SUFFIX.search(value)
        link = _LINK_SUFFIX.search(value)
        if link and not (
            link["separator"] or "|" in raw[:prefix] or date or _ROLE_LINE.fullmatch(following)
            or _DATE_SUFFIX.fullmatch(following)
        ):
            link = None

        # Find the full date before splitting the title, so a date-only line leaves no title.
        suffix = link or date
        header = value[:suffix.start()] if suffix is not None else value
        name, separator, stack = header.partition("|")
        inline_stack = bool(separator and _INLINE_STACK.fullmatch(stack.strip()))
        if suffix is not None or (inline_stack and _ENTRY_BULLET.match(following)):
            end = len(name) if inline_stack else len(header)
        elif _TECH_LINE.match(following) and not value.endswith((".", "!", "?", ":", ";", ",")):
            end = len(value)
        else:
            # A standalone line introducing bullets can be an unmarked title. Keep its
            # source for review without promoting that line to a confirmed project.
            if (
                _ENTRY_BULLET.match(following)
                and not _ENTRY_BULLET.match(raw.lstrip())
                and not _INLINE_STACK.fullmatch(value)
                and not value.endswith((".", "!", "?", ":", ";", ","))
            ):
                yield None, line.start() + prefix, line.end()
            continue

        title = " ".join(value[:end].strip(" |—–-:").split())
        if title:
            yield title, line.start() + prefix, line.start() + prefix + end


SectionSource = tuple[Chunk, str, float]


@dataclass
class ProjectScan:
    found_section: bool
    entries: list[tuple[str, list[SectionSource]]] = field(default_factory=list)
    review_sources: list[SectionSource] = field(default_factory=list)


def _covering_sources(
    document_rows: Sequence, starts: list[int], start: int, stop: int,
) -> list[SectionSource]:
    evidence = []
    for offset, (chunk, filename, cosine_distance) in zip(starts, document_rows):
        if offset >= stop:
            break
        chunk_end = offset + len(chunk.content)
        if chunk_end > start:
            evidence.append((chunk, filename, 1.0 - float(cosine_distance)))
            if chunk_end >= stop:
                break
            start = chunk_end
    return evidence


def project_titles(
    db: Session, user_id: int, document_ids: list[int] | None, query_vector: list[float],
) -> ProjectScan:
    """Read the scoped Projects sections and keep separate evidence for uncertain entries."""
    anchor = aliased(Chunk)
    has_projects = select(anchor.id).where(
        anchor.document_id == Document.id, anchor.content.op("~*")(_PROJECT_HEADING),
    ).exists()
    distance = Chunk.embedding.cosine_distance(query_vector)
    statement = (
        select(Chunk, Document.filename, distance)
        .join(Document, Chunk.document_id == Document.id)
        .where(Document.user_id == user_id, Document.status == STATUS_READY, has_projects)
        .order_by(Chunk.document_id, Chunk.chunk_index)
        .limit(_MAX_CHUNKS + 1)
    )
    if document_ids:
        statement = statement.where(Document.id.in_(document_ids))
    rows = db.execute(statement).all()
    scan = ProjectScan(found_section=bool(rows))
    if len(rows) > _MAX_CHUNKS:
        return scan

    for _, group in groupby(rows, key=lambda row: row[0].document_id):
        document_rows = list(group)
        chunks = [row[0] for row in document_rows]
        text, starts = _join_chunks(chunks)
        heading = re.search(_PROJECT_HEADING, text, re.IGNORECASE)
        if heading is None:
            continue
        section = text[heading.end():]
        if end := _SECTION_END.search(section):
            section = section[:end.start()]
        seen: set[str] = set()
        for title, start, stop in _title_spans(section):
            evidence = _covering_sources(document_rows, starts, start + heading.end(), stop + heading.end())
            if title is None:
                scan.review_sources.extend(evidence)
            elif title.casefold() not in seen and evidence:
                scan.entries.append((title, evidence))
                seen.add(title.casefold())
        if not seen:
            scan.review_sources.extend(
                _covering_sources(document_rows, starts, heading.start(), heading.end() + len(section))[:2]
            )
    return scan
