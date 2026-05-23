from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .config import settings
from .models import DraftType
from .service import LegalDraftService


app = FastAPI(
    title="Ambitio Legal Drafting AI",
    description="Grounded document processing, retrieval, drafting, and edit-learning workflow.",
    version="0.1.0",
)

service = LegalDraftService()


class DraftRequest(BaseModel):
    matter_id: str = Field(..., min_length=1)
    draft_type: DraftType = "internal_memo"
    task_instruction: str | None = None
    top_k: int = Field(default=8, ge=1, le=20)


class QueryRequest(BaseModel):
    matter_id: str
    query: str
    top_k: int = Field(default=5, ge=1, le=20)
    draft_type: str | None = None


class EditRequest(BaseModel):
    matter_id: str
    original_draft: str
    edited_draft: str
    draft_id: int | None = None
    operator_id: str | None = None
    draft_type: str | None = None


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "groq_enabled": bool(settings.groq_api_key),
        "db_path": str(settings.app_db_path),
    }


@app.post("/ingest")
async def ingest(matter_id: str, files: list[UploadFile] = File(...)) -> dict:
    if not matter_id.strip():
        raise HTTPException(status_code=400, detail="matter_id is required")

    results = []
    for uploaded in files:
        data = await uploaded.read()
        if not data:
            results.append({"filename": uploaded.filename, "error": "empty file"})
            continue
        max_bytes = settings.max_upload_mb * 1024 * 1024
        if len(data) > max_bytes:
            results.append({"filename": uploaded.filename, "error": f"file exceeds {settings.max_upload_mb} MB"})
            continue
        try:
            results.append(service.ingest_uploaded_bytes(data, uploaded.filename or "uploaded_file", matter_id))
        except Exception as exc:
            results.append({"filename": uploaded.filename, "error": str(exc)})

    return {"matter_id": matter_id, "results": results}


@app.post("/draft")
def draft(req: DraftRequest) -> dict:
    result = service.draft(
        matter_id=req.matter_id,
        draft_type=req.draft_type,
        task_instruction=req.task_instruction,
        top_k=req.top_k,
    )
    return {
        "draft_id": result.draft_id,
        "matter_id": result.matter_id,
        "draft_type": result.draft_type,
        "draft_markdown": result.draft_markdown,
        "evidence": [e.compact(max_chars=1000) for e in result.evidence],
        "warnings": result.warnings,
        "learned_rules_used": result.learned_rules_used,
    }


@app.post("/query")
def query(req: QueryRequest) -> dict:
    return {
        "matter_id": req.matter_id,
        "query": req.query,
        "evidence": service.query(req.matter_id, req.query, req.top_k, req.draft_type),
    }


@app.post("/edits")
def edits(req: EditRequest) -> dict:
    if not req.original_draft.strip() or not req.edited_draft.strip():
        raise HTTPException(status_code=400, detail="Both original_draft and edited_draft are required")
    return service.save_edit(
        matter_id=req.matter_id,
        draft_id=req.draft_id,
        operator_id=req.operator_id,
        original_draft=req.original_draft,
        edited_draft=req.edited_draft,
        draft_type=req.draft_type,
    )


@app.get("/matters/{matter_id}")
def matter_status(matter_id: str) -> dict:
    return service.matter_status(matter_id)
