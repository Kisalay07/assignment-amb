from pathlib import Path
from legal_draft_ai.database import Database
from legal_draft_ai.edit_learning import EditLearningEngine


def test_edit_learning_creates_rule(tmp_path: Path):
    db = Database(tmp_path / "test.sqlite3")
    engine = EditLearningEngine(db)
    original = "# Draft\n- The title is clear."
    edited = "# Draft\n- The title appears supported, but missing encumbrance certificate must be verified.\n\n## Risk\n- Verify OCR."
    result = engine.capture_and_learn("m1", original, edited, draft_type="title_review_summary")
    assert result["edit_id"] > 0
    assert len(result["rules_learned"]) >= 1
    assert db.get_active_rules("title_review_summary")
