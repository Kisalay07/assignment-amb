from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterable

from .chunking import chunk_pages
from .config import settings
from .database import Database
from .document_processor import DocumentProcessor
from .drafting import GroundedDrafter
from .edit_learning import EditLearningEngine
from .models import DraftResult, DraftType, ProcessedDocument
from .retrieval import HybridRetriever
from .utils import safe_filename


class LegalDraftService:
    def __init__(self, db: Database | None = None):
        self.db = db or Database()
        self.processor = DocumentProcessor()
        self.retriever = HybridRetriever(self.db)
        self.drafter = GroundedDrafter(self.db, self.retriever)
        self.edit_engine = EditLearningEngine(self.db)

    def ingest_file(self, file_path: Path, matter_id: str, original_name: str | None = None) -> dict:
        processed = self.processor.process(file_path, matter_id, original_name)
        provisional_chunks = chunk_pages(
            document_id=0,
            matter_id=matter_id,
            filename=processed.filename,
            pages=processed.pages,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        document_id = self.db.save_processed_document(processed, provisional_chunks)
        return {
            "document_id": document_id,
            "filename": processed.filename,
            "pages": len(processed.pages),
            "structured_fields": processed.structured_fields,
            "warnings": processed.warnings,
        }

    def ingest_uploaded_bytes(self, data: bytes, filename: str, matter_id: str) -> dict:
        upload_dir = settings.app_data_dir / "uploads" / matter_id
        upload_dir.mkdir(parents=True, exist_ok=True)
        safe_name = safe_filename(filename)
        path = upload_dir / safe_name
        path.write_bytes(data)
        return self.ingest_file(path, matter_id=matter_id, original_name=safe_name)

    def draft(
        self,
        matter_id: str,
        draft_type: DraftType = "internal_memo",
        task_instruction: str | None = None,
        top_k: int | None = None,
    ) -> DraftResult:
        return self.drafter.generate_draft(
            matter_id=matter_id,
            draft_type=draft_type,
            task_instruction=task_instruction,
            top_k=top_k or settings.top_k,
            save=True,
        )

    def query(self, matter_id: str, query: str, top_k: int = 5, draft_type: str | None = None) -> list[dict]:
        evidence = self.retriever.retrieve(matter_id, query, top_k=top_k, draft_type=draft_type)
        return [e.compact(max_chars=1200) for e in evidence]

    def save_edit(
        self,
        matter_id: str,
        original_draft: str,
        edited_draft: str,
        draft_id: int | None = None,
        operator_id: str | None = None,
        draft_type: str | None = None,
    ) -> dict:
        return self.edit_engine.capture_and_learn(
            matter_id=matter_id,
            draft_id=draft_id,
            operator_id=operator_id,
            original_draft=original_draft,
            edited_draft=edited_draft,
            draft_type=draft_type,
        )

    def matter_status(self, matter_id: str) -> dict:
        chunks = self.db.list_matter_chunks(matter_id)
        fields = self.db.get_structured_fields(matter_id)
        warnings = self.db.get_matter_warnings(matter_id)
        drafts = self.db.get_recent_drafts(matter_id)
        return {
            "matter_id": matter_id,
            "chunk_count": len(chunks),
            "structured_fields": fields,
            "warnings": warnings,
            "recent_drafts": drafts,
        }
