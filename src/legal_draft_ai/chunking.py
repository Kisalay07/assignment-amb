from __future__ import annotations

from .models import Chunk, PageExtraction
from .utils import sentence_split


def chunk_pages(
    *,
    document_id: int,
    matter_id: str,
    filename: str,
    pages: list[PageExtraction],
    chunk_size: int = 900,
    chunk_overlap: int = 180,
) -> list[Chunk]:
    chunks: list[Chunk] = []

    for page in pages:
        text = page.text.strip()
        if not text:
            continue
        page_chunks = chunk_text(text, chunk_size=chunk_size, overlap=chunk_overlap)
        for idx, chunk_text_value in enumerate(page_chunks, start=1):
            chunks.append(
                Chunk(
                    document_id=document_id,
                    matter_id=matter_id,
                    filename=filename,
                    page_number=page.page_number,
                    chunk_index=idx,
                    text=chunk_text_value,
                    extraction_method=page.method,
                    confidence=page.confidence,
                )
            )
    return chunks


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 180) -> list[str]:
    text = text.strip()
    if len(text) <= chunk_size:
        return [text]

    sentences = sentence_split(text)
    if len(sentences) <= 1:
        return _sliding_window(text, chunk_size, overlap)

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in sentences:
        sentence_len = len(sentence)
        if current and current_len + sentence_len + 1 > chunk_size:
            chunk = " ".join(current).strip()
            chunks.append(chunk)
            # Keep overlap from the end by sentence.
            overlap_sentences: list[str] = []
            overlap_len = 0
            for prev in reversed(current):
                if overlap_len + len(prev) > overlap:
                    break
                overlap_sentences.insert(0, prev)
                overlap_len += len(prev) + 1
            current = overlap_sentences
            current_len = sum(len(s) + 1 for s in current)

        current.append(sentence)
        current_len += sentence_len + 1

    if current:
        chunks.append(" ".join(current).strip())

    # Hard split any abnormal chunk.
    normalized: list[str] = []
    for chunk in chunks:
        if len(chunk) <= chunk_size * 1.25:
            normalized.append(chunk)
        else:
            normalized.extend(_sliding_window(chunk, chunk_size, overlap))
    return [c for c in normalized if c.strip()]


def _sliding_window(text: str, size: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    start = 0
    step = max(1, size - overlap)
    while start < len(text):
        chunk = text[start : start + size].strip()
        if chunk:
            chunks.append(chunk)
        start += step
    return chunks
