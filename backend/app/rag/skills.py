"""Locate explicit skills sections for broad skills-list questions."""

import re
from itertools import groupby

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models import STATUS_READY, Chunk, Document
from app.rag.chunk_text import covering_sources, join_chunks

_HEADING = r"(^|\n)[ \t]*((technical|professional|core|key|relevant) )?skills[ \t]*:?[ \t]*(\r?\n|$)"
_END = re.compile(
    r"^[ \t]*(?:(?:selected|personal|academic|technical|featured) )?projects|"
    r"^[ \t]*(?:experience|work experience|professional experience|education|certifications|"
    r"achievements|awards|publications|interests|leadership(?: & extracurricular)?|"
    r"extracurricular(?: activities)?|references|languages spoken)",
    re.IGNORECASE | re.MULTILINE,
)
_FRAMING = set(
    "a all are can candidate cv document does file from give have in is list listed me mentioned"
    " my of pdf person please provided relevant resume résumé show skills technical the this"
    " to tell what which you their here included".split()
)
_MAX_CHUNKS = 512


def skills_question(question: str) -> bool:
    words = set(re.findall(r"[^\W_]+", question.casefold()))
    return "skills" in words and words <= _FRAMING


def find_skills(db: Session, user_id: int, document_ids: list[int] | None, vector: list[float]):
    heading_chunk = aliased(Chunk)
    has_heading = select(heading_chunk.id).where(
        heading_chunk.document_id == Document.id, heading_chunk.content.op("~*")(_HEADING),
    ).exists()
    stmt = (
        select(Chunk, Document.filename, Chunk.embedding.cosine_distance(vector))
        .join(Document)
        .where(Document.user_id == user_id, Document.status == STATUS_READY, has_heading)
        .order_by(Chunk.document_id, Chunk.chunk_index)
        .limit(_MAX_CHUNKS + 1)
    )
    if document_ids:
        stmt = stmt.where(Chunk.document_id.in_(document_ids))
    rows = db.execute(stmt).all()
    if len(rows) > _MAX_CHUNKS:
        return []

    sections = []
    for _, group in groupby(rows, key=lambda row: row[0].document_id):
        group = list(group)
        text, starts = join_chunks([row[0] for row in group])
        heading = re.search(_HEADING, text, re.IGNORECASE)
        if heading is None:
            continue
        content = text[heading.end():]
        end = next(
            (line.start() for line in re.finditer(r"[^\r\n]+", content)
             if _END.fullmatch(line[0].strip().rstrip(":"))),
            len(content),
        )
        entries = []
        for line in re.finditer(r"[^\r\n]+", content[:end]):
            value = line[0].strip().lstrip("•–- ").strip()
            evidence = covering_sources(group, starts, heading.end() + line.start(), heading.end() + line.end())
            if value and evidence:
                entries.append((value, evidence))
        if entries:
            sections.append((group[0][1], entries))
    return sections
