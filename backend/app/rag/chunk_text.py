"""Reconstruct contiguous text from overlapping stored chunks."""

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
