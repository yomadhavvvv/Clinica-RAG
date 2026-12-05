"""Recognize project-title questions and read titles from a document's Projects section."""

import re
from itertools import groupby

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
_TITLE = re.compile(
    r"^[ \t]*(?:[-–—•\x7f][ \t]+)?(?P<title>[^\s\n][^\n]*?)(?:"
    r"[ \t]*[|—–-][ \t]*(?:GitHub|GitLab|Source Code|Live Demo)\b[^\n]*"
    rf"|[ \t]+{_DATE_RANGE}[ \t]*\r?$"
    r"|[ \t]*(?=\r?\n[ \t]*(?:[-–—•\x7f][ \t]*)?(?:Tech Stack|Technologies)[ \t]*:))",
    re.IGNORECASE | re.MULTILINE,
)
_INTENT_WORDS = {"list", "name", "names", "show", "tell", "give", "what", "which", "title", "titles"}
_LIST_WORDS = _INTENT_WORDS | {
    "a", "all", "an", "are", "can", "could", "cv", "document", "file", "here", "in", "included", "is",
    "listed", "me", "mentioned", "my", "of", "on", "pdf", "please", "project", "projects", "resume",
    "résumé", "the", "these", "this", "to", "were", "would", "you",
}
_MAX_CHUNKS = 512


def asks_for_project_titles(question: str) -> bool:
    words = set(re.findall(r"[^\W_]+", question.casefold()))
    return bool(words & {"project", "projects"} and words & _INTENT_WORDS and words <= _LIST_WORDS)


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


def project_titles(
    db: Session, user_id: int, document_ids: list[int] | None, query_vector: list[float],
) -> list[tuple[str, list[tuple[Chunk, str, float]]]]:
    """Return verbatim titles and their covering chunks, within the active document scope."""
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
    if len(rows) > _MAX_CHUNKS:
        return []

    entries = []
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
        for match in _TITLE.finditer(section):
            title = " ".join(match["title"].split()).strip(" |—–-:")
            if not title or title.casefold() in seen:
                continue
            start, stop = (heading.end() + offset for offset in match.span("title"))
            evidence = []
            for index, (chunk, filename, cosine_distance) in enumerate(document_rows):
                if starts[index] >= stop:
                    break
                chunk_end = starts[index] + len(chunk.content)
                if chunk_end > start:
                    evidence.append((chunk, filename, 1.0 - float(cosine_distance)))
                    if chunk_end >= stop:
                        break
                    start = chunk_end
            if evidence:
                entries.append((title, evidence))
                seen.add(title.casefold())
    return entries
