from pathlib import Path
from legal_draft_ai.database import Database
from legal_draft_ai.service import LegalDraftService


def test_end_to_end_text_ingest_draft(tmp_path: Path):
    sample = tmp_path / "sample.txt"
    sample.write_text(
        "Sale Deed. Seller: A. Purchaser: B. Property: Plot 1. Consideration: Rs. 1000. Registration No: REG-1.",
        encoding="utf-8",
    )
    db = Database(tmp_path / "test.sqlite3")
    service = LegalDraftService(db)
    ingest = service.ingest_file(sample, "matter-1")
    assert ingest["document_id"] > 0
    ev = service.query("matter-1", "seller purchaser property", top_k=3)
    assert ev
    draft = service.draft("matter-1", "title_review_summary")
    assert "[D" in draft.draft_markdown
    assert draft.evidence
