"""Reconstruct contiguous text from overlapping stored chunks."""

from collections.abc import Sequence

from app.models import Chunk


def join_chunks(chunks: list[Chunk]) -> tuple[str, list[int]]:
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

def covering_sources(
    document_rows: Sequence, starts: list[int], start: int, stop: int,
):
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
