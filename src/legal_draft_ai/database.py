from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import settings
from .models import Chunk, Evidence, ProcessedDocument


class Database:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or settings.app_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    matter_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_hash TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    structured_fields_json TEXT NOT NULL DEFAULT '{}',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(matter_id, file_hash)
                );

                CREATE TABLE IF NOT EXISTS pages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    page_number INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    method TEXT NOT NULL,
                    confidence REAL,
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    UNIQUE(document_id, page_number)
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    matter_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    page_number INTEGER NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    citation_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    extraction_method TEXT NOT NULL,
                    confidence REAL,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
                    UNIQUE(document_id, page_number, chunk_index)
                );

                CREATE TABLE IF NOT EXISTS drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    matter_id TEXT NOT NULL,
                    draft_type TEXT NOT NULL,
                    task_instruction TEXT,
                    draft_markdown TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    learned_rules_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS operator_edits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    matter_id TEXT NOT NULL,
                    draft_id INTEGER,
                    operator_id TEXT,
                    original_draft TEXT NOT NULL,
                    edited_draft TEXT NOT NULL,
                    diff_summary_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(draft_id) REFERENCES drafts(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS learned_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope TEXT NOT NULL DEFAULT 'global',
                    draft_type TEXT,
                    pattern_type TEXT NOT NULL DEFAULT 'other',
                    rule_text TEXT NOT NULL,
                    support_count INTEGER NOT NULL DEFAULT 1,
                    confidence REAL NOT NULL DEFAULT 0.5,
                    source_edit_id INTEGER,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(scope, draft_type, rule_text)
                );
                -- Idempotent migration for existing DBs
                CREATE INDEX IF NOT EXISTS idx_rules_pattern_type ON learned_rules(pattern_type);
                CREATE INDEX IF NOT EXISTS idx_rules_draft_type ON learned_rules(draft_type, active);
                """
            )

    def save_processed_document(self, doc: ProcessedDocument, chunks: list[Chunk]) -> int:
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM documents WHERE matter_id = ? AND file_hash = ?",
                (doc.matter_id, doc.file_hash),
            ).fetchone()
            if existing:
                document_id = int(existing["id"])
                # Replace pages and chunks for idempotent re-ingest.
                conn.execute("DELETE FROM pages WHERE document_id = ?", (document_id,))
                conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
                conn.execute(
                    """
                    UPDATE documents
                    SET filename=?, mime_type=?, structured_fields_json=?, warnings_json=?
                    WHERE id=?
                    """,
                    (
                        doc.filename,
                        doc.mime_type,
                        json.dumps(doc.structured_fields, ensure_ascii=False),
                        json.dumps(doc.warnings, ensure_ascii=False),
                        document_id,
                    ),
                )
            else:
                cur = conn.execute(
                    """
                    INSERT INTO documents (matter_id, filename, file_hash, mime_type, structured_fields_json, warnings_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc.matter_id,
                        doc.filename,
                        doc.file_hash,
                        doc.mime_type,
                        json.dumps(doc.structured_fields, ensure_ascii=False),
                        json.dumps(doc.warnings, ensure_ascii=False),
                    ),
                )
                document_id = int(cur.lastrowid)

            for page in doc.pages:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO pages
                    (document_id, page_number, text, method, confidence, warnings_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        page.page_number,
                        page.text,
                        page.method,
                        page.confidence,
                        json.dumps(page.warnings, ensure_ascii=False),
                    ),
                )

            for chunk in chunks:
                citation_id = f"D{document_id}:p{chunk.page_number}:c{chunk.chunk_index:03d}"
                conn.execute(
                    """
                    INSERT OR REPLACE INTO chunks
                    (document_id, matter_id, filename, page_number, chunk_index, citation_id,
                     text, extraction_method, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        doc.matter_id,
                        doc.filename,
                        chunk.page_number,
                        chunk.chunk_index,
                        citation_id,
                        chunk.text,
                        chunk.extraction_method,
                        chunk.confidence,
                    ),
                )
            return document_id

    def list_matter_chunks(self, matter_id: str) -> list[Evidence]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT citation_id, document_id, filename, page_number, chunk_index,
                       0.0 AS score, text, extraction_method, confidence
                FROM chunks
                WHERE matter_id = ?
                ORDER BY document_id, page_number, chunk_index
                """,
                (matter_id,),
            ).fetchall()
        return [self._row_to_evidence(row) for row in rows]

    def get_structured_fields(self, matter_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT filename, structured_fields_json, warnings_json FROM documents WHERE matter_id=? ORDER BY id",
                (matter_id,),
            ).fetchall()
        merged: dict[str, Any] = {"documents": []}
        for row in rows:
            fields = json.loads(row["structured_fields_json"] or "{}")
            warnings = json.loads(row["warnings_json"] or "[]")
            merged["documents"].append(
                {"filename": row["filename"], "fields": fields, "warnings": warnings}
            )
        return merged

    def get_matter_warnings(self, matter_id: str) -> list[str]:
        warnings: list[str] = []
        with self.connect() as conn:
            doc_rows = conn.execute(
                "SELECT filename, warnings_json FROM documents WHERE matter_id=?",
                (matter_id,),
            ).fetchall()
            page_rows = conn.execute(
                """
                SELECT d.filename, p.page_number, p.warnings_json
                FROM pages p JOIN documents d ON d.id = p.document_id
                WHERE d.matter_id=?
                """,
                (matter_id,),
            ).fetchall()
        for row in doc_rows:
            for warning in json.loads(row["warnings_json"] or "[]"):
                warnings.append(f"{row['filename']}: {warning}")
        for row in page_rows:
            for warning in json.loads(row["warnings_json"] or "[]"):
                warnings.append(f"{row['filename']} page {row['page_number']}: {warning}")
        return warnings

    def save_draft(
        self,
        matter_id: str,
        draft_type: str,
        task_instruction: str | None,
        draft_markdown: str,
        evidence: list[Evidence],
        warnings: list[str],
        learned_rules: list[str],
    ) -> int:
        evidence_json = json.dumps([e.compact(max_chars=1600) for e in evidence], ensure_ascii=False)
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO drafts
                (matter_id, draft_type, task_instruction, draft_markdown, evidence_json, warnings_json, learned_rules_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    matter_id,
                    draft_type,
                    task_instruction,
                    draft_markdown,
                    evidence_json,
                    json.dumps(warnings, ensure_ascii=False),
                    json.dumps(learned_rules, ensure_ascii=False),
                ),
            )
            return int(cur.lastrowid)

    def save_operator_edit(
        self,
        matter_id: str,
        draft_id: int | None,
        operator_id: str | None,
        original_draft: str,
        edited_draft: str,
        diff_summary: dict[str, Any],
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO operator_edits
                (matter_id, draft_id, operator_id, original_draft, edited_draft, diff_summary_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    matter_id,
                    draft_id,
                    operator_id,
                    original_draft,
                    edited_draft,
                    json.dumps(diff_summary, ensure_ascii=False),
                ),
            )
            return int(cur.lastrowid)

    def upsert_rule(
        self,
        rule: "str | dict",
        scope: str = "global",
        draft_type: str | None = None,
        confidence_delta: float = 0.1,
        source_edit_id: int | None = None,
    ) -> None:
        """
        Accepts either a plain string rule or a typed dict:
          {"description": "...", "pattern_type": "tone|structure|..."}
        Bumps support_count and confidence on duplicate; inserts otherwise.
        """
        if isinstance(rule, dict):
            rule_text = " ".join(rule.get("description", "").split())
            pattern_type = rule.get("pattern_type", "other")
        else:
            rule_text = " ".join(rule.split())
            pattern_type = "other"

        if not rule_text:
            return

        with self.connect() as conn:
            # Attempt to add pattern_type column for existing DBs (idempotent)
            try:
                conn.execute("ALTER TABLE learned_rules ADD COLUMN pattern_type TEXT NOT NULL DEFAULT 'other'")
            except Exception:
                pass

            row = conn.execute(
                """
                SELECT id, support_count, confidence
                FROM learned_rules
                WHERE scope=? AND COALESCE(draft_type, '')=COALESCE(?, '') AND rule_text=?
                """,
                (scope, draft_type, rule_text),
            ).fetchone()
            if row:
                new_support = int(row["support_count"]) + 1
                new_conf = min(0.95, float(row["confidence"]) + confidence_delta)
                conn.execute(
                    """
                    UPDATE learned_rules
                    SET support_count=?, confidence=?, pattern_type=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (new_support, new_conf, pattern_type, row["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO learned_rules
                    (scope, draft_type, pattern_type, rule_text, confidence, source_edit_id)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (scope, draft_type, pattern_type, rule_text, 0.55, source_edit_id),
                )

    def get_active_rules(
        self,
        draft_type: str | None = None,
        pattern_type: str | None = None,
        limit: int = 12,
    ) -> list[str]:
        """Returns rule_text strings, ordered by confidence × support_count."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT rule_text, pattern_type, confidence, support_count
                FROM learned_rules
                WHERE active=1
                  AND (draft_type IS NULL OR draft_type=?)
                  AND (? IS NULL OR pattern_type=?)
                ORDER BY (confidence * support_count) DESC, updated_at DESC
                LIMIT ?
                """,
                (draft_type, pattern_type, pattern_type, limit),
            ).fetchall()
        return [str(row["rule_text"]) for row in rows]

    def get_active_rules_typed(
        self,
        draft_type: str | None = None,
        limit: int = 12,
    ) -> list[dict]:
        """Returns full rule dicts including pattern_type for UI display."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, rule_text, pattern_type, confidence, support_count, draft_type, created_at
                FROM learned_rules
                WHERE active=1 AND (draft_type IS NULL OR draft_type=?)
                ORDER BY (confidence * support_count) DESC, updated_at DESC
                LIMIT ?
                """,
                (draft_type, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def deactivate_rule(self, rule_id: int) -> None:
        """Operator can remove a learned rule they don't want applied."""
        with self.connect() as conn:
            conn.execute("UPDATE learned_rules SET active=0 WHERE id=?", (rule_id,))

    def get_recent_drafts(self, matter_id: str, limit: int = 10) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, draft_type, task_instruction, created_at, draft_markdown
                FROM drafts
                WHERE matter_id=?
                ORDER BY id DESC
                LIMIT ?
                """,
                (matter_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def _row_to_evidence(self, row: sqlite3.Row) -> Evidence:
        return Evidence(
            citation_id=row["citation_id"],
            document_id=int(row["document_id"]),
            filename=row["filename"],
            page_number=int(row["page_number"]),
            chunk_index=int(row["chunk_index"]),
            score=float(row["score"]),
            text=row["text"],
            extraction_method=row["extraction_method"],
            confidence=row["confidence"],
        )
