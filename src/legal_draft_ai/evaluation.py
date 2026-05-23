from __future__ import annotations

import re
import tempfile
from pathlib import Path
from statistics import mean
from typing import Any

from .database import Database
from .service import LegalDraftService

# Citation pattern for this project: [D1:p2:c003]
CITATION_RE = re.compile(r"\[D\d+:p\d+:c\d{3}\]")


# ── Grounding metrics ─────────────────────────────────────────────────────────

def compute_grounding_score(draft_text: str) -> float:
    """
    Fraction of substantive bullets/sentences that carry at least one citation.
    Excludes headers, short lines, boilerplate.
    """
    lines = draft_text.splitlines()
    substantive = [
        l for l in lines
        if len(l.strip()) > 40
        and not l.strip().startswith("#")
        and not l.strip().startswith(">")
    ]
    if not substantive:
        return 0.0
    cited = [l for l in substantive if CITATION_RE.search(l)]
    return round(len(cited) / len(substantive), 3)


def compute_citation_density(draft_text: str) -> float:
    """Citations per 100 words."""
    words = len(draft_text.split())
    citations = len(CITATION_RE.findall(draft_text))
    return round((citations / max(words, 1)) * 100, 2)


def compute_edit_acceptance_rate(original: str, edited: str) -> float:
    """difflib ratio — how much of the AI draft the operator kept."""
    import difflib
    return round(difflib.SequenceMatcher(None, original, edited).ratio(), 3)


def find_uncited_sentences(draft_text: str) -> list[str]:
    """Return substantive lines that have no citation — hallucination risk."""
    boilerplate = {
        "not legal advice", "source material", "operator review",
        "recommended next steps", "verify", "check whether", "not found",
        "unable to generate", "learned operator", "needs source review",
    }
    lines = draft_text.splitlines()
    uncited = []
    for line in lines:
        stripped = line.strip()
        if (
            len(stripped) > 50
            and not stripped.startswith("#")
            and not stripped.startswith(">")
            and not CITATION_RE.search(stripped)
            and not any(phrase in stripped.lower() for phrase in boilerplate)
        ):
            uncited.append(stripped)
    return uncited


def evaluate_draft(
    draft_text: str,
    original_draft: str | None = None,
    edited_draft: str | None = None,
    pattern_count: int = 0,
) -> dict[str, Any]:
    """Single-call evaluation for use in Streamlit UI and API."""
    gs = compute_grounding_score(draft_text)
    cd = compute_citation_density(draft_text)
    ear = compute_edit_acceptance_rate(original_draft, edited_draft) if original_draft and edited_draft else None
    uncited = find_uncited_sentences(draft_text)

    notes = []
    if gs < 0.5:
        notes.append("Low grounding score — review uncited lines for hallucination risk.")
    if cd < 1.0:
        notes.append("Low citation density — retrieval may need broader query or more chunks.")
    if ear is not None and ear < 0.6:
        notes.append("Operator made substantial edits — valuable training signal captured.")
    if uncited:
        notes.append(f"{len(uncited)} line(s) have no citation and may need review.")

    return {
        "grounding_score": gs,
        "citation_density": cd,
        "edit_acceptance_rate": ear,
        "uncited_line_count": len(uncited),
        "uncited_lines": uncited[:5],
        "active_pattern_count": pattern_count,
        "notes": notes,
    }


# ── End-to-end rubric evaluation ──────────────────────────────────────────────

SAMPLE_QUERIES = [
    {"query": "seller purchaser property consideration", "expected_terms": ["seller", "purchaser", "consideration"], "matter_id": "eval-title"},
    {"query": "notice deadline payment breach", "expected_terms": ["notice", "days", "payment"], "matter_id": "eval-notice"},
]


def run_evaluation() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "eval.sqlite3")
        service = LegalDraftService(db=db)

        root = Path(__file__).resolve().parents[4]
        sample_dir = root / "sample_data"

        ingested = []
        for fname, mid in [("title_deed_messy.txt", "eval-title"), ("legal_notice_noisy.txt", "eval-notice")]:
            fpath = sample_dir / fname
            if fpath.exists():
                ingested.append(service.ingest_file(fpath, mid))

        extraction_passes = [
            item["pages"] >= 1 and bool(item.get("structured_fields"))
            for item in ingested
        ]
        extraction_methods = [
            item.get("structured_fields", {}).get("_extraction_method", "unknown")
            for item in ingested
        ]

        retrieval_hits = []
        for case in SAMPLE_QUERIES:
            evidence = service.query(case["matter_id"], case["query"], top_k=5)
            joined = " ".join(e["text"].lower() for e in evidence)
            retrieval_hits.append(any(term in joined for term in case["expected_terms"]))

        draft = service.draft("eval-title", "title_review_summary")
        draft_eval = evaluate_draft(draft.draft_markdown)
        edited = draft.draft_markdown + "\n\n## Operator Added Review Note\n- Use cautious wording and list missing encumbrance certificate explicitly."
        edit_result = service.save_edit(
            matter_id="eval-title",
            draft_id=draft.draft_id,
            draft_type="title_review_summary",
            original_draft=draft.draft_markdown,
            edited_draft=edited,
            operator_id="eval-operator",
        )

        future_draft = service.draft("eval-title", "title_review_summary")
        future_eval = evaluate_draft(future_draft.draft_markdown)
        grounding_improved = future_eval["grounding_score"] >= draft_eval["grounding_score"]

        return {
            "extraction_coverage_pass": all(extraction_passes),
            "extraction_methods": extraction_methods,
            "retrieval_recall_at_5": mean(1.0 if x else 0.0 for x in retrieval_hits),
            "grounding_score_first_draft": draft_eval["grounding_score"],
            "grounding_score_after_learning": future_eval["grounding_score"],
            "citation_density_first_draft": draft_eval["citation_density"],
            "edit_rules_learned": len(edit_result.get("rules_typed", edit_result.get("rules_learned", []))),
            "future_draft_rules_used": len(future_draft.learned_rules_used),
            "grounding_maintained_after_learning": grounding_improved,
            "notes": [
                "Grounding scores depend on whether Groq generates citations correctly.",
                "OCR quality depends on local Tesseract availability.",
                "Semantic retrieval active: " + str(_check_semantic()),
            ],
        }


def _check_semantic() -> bool:
    try:
        from sentence_transformers import SentenceTransformer
        return True
    except Exception:
        return False


def main() -> None:
    import json
    print(json.dumps(run_evaluation(), indent=2))


if __name__ == "__main__":
    main()
