from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


DraftType = Literal[
    "title_review_summary",
    "case_fact_summary",
    "notice_summary",
    "document_checklist",
    "internal_memo",
]


@dataclass
class PageExtraction:
    page_number: int
    text: str
    method: str
    confidence: float | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class ProcessedDocument:
    matter_id: str
    filename: str
    file_hash: str
    mime_type: str
    pages: list[PageExtraction]
    structured_fields: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    document_id: int
    matter_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    extraction_method: str
    confidence: float | None

    @property
    def citation_id(self) -> str:
        return f"D{self.document_id}:p{self.page_number}:c{self.chunk_index:03d}"


@dataclass
class Evidence:
    citation_id: str
    document_id: int
    filename: str
    page_number: int
    chunk_index: int
    score: float
    text: str
    extraction_method: str
    confidence: float | None

    def compact(self, max_chars: int = 900) -> dict[str, Any]:
        text = self.text.strip()
        if len(text) > max_chars:
            text = text[: max_chars - 3].rstrip() + "..."
        return {
            "citation_id": self.citation_id,
            "filename": self.filename,
            "page_number": self.page_number,
            "score": round(self.score, 4),
            "text": text,
            "method": self.extraction_method,
            "confidence": self.confidence,
        }


@dataclass
class DraftResult:
    draft_id: int | None
    matter_id: str
    draft_type: DraftType
    draft_markdown: str
    evidence: list[Evidence]
    warnings: list[str]
    learned_rules_used: list[str]
