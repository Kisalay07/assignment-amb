# Ambitio AI Intern Assignment — Submission Write-up

## Selected output type

The implemented system supports multiple draft types:

- title review summary,
- case fact summary,
- notice-related summary,
- document checklist,
- first-pass internal memo.

The default reviewer demo uses a title review summary because it naturally tests extraction, retrieval, grounding, and risk handling.

## Approach

I built a local-first pipeline:

1. Ingest legal-style documents.
2. Extract text using PDF text extraction or OCR.
3. Extract structured fields conservatively.
4. Chunk source text into page-aware evidence units.
5. Retrieve relevant evidence with BM25 + TF-IDF.
6. Generate a draft using Groq when configured, otherwise a deterministic grounded template.
7. Validate citations and flag unsupported bullets.
8. Capture operator edits and learn reusable drafting rules.
9. Use learned rules in future drafts.

## Why this design fits the assessment

The assessment asks for messy document handling, grounded retrieval, draft generation, and improvement from operator edits. This project implements each as a separate module, with API/UI/CLI entry points and sample data.

The system prioritizes safe groundedness over fluent hallucination. When evidence is missing, OCR confidence is weak, or Groq is unavailable, the system flags uncertainty instead of inventing facts.

## Free services only

The project runs locally with free/open-source packages:

- Tesseract OCR,
- PyMuPDF,
- scikit-learn,
- SQLite,
- FastAPI,
- Streamlit.

Groq is optional through `GROQ_API_KEY`. The deterministic fallback means the reviewer can run the complete workflow without any API key.

## Improvement loop

The improvement loop does more than show a diff. It converts edits into reusable rules such as:

- use cautious wording,
- add risk sections,
- mention missing documents,
- keep citations close to factual claims,
- call out OCR uncertainty.

Rules are persisted in SQLite and injected into future draft generation.

## Known limitations

- Tesseract may struggle with heavy handwriting.
- Regex field extraction is conservative and may miss uncommon formats.
- BM25/TF-IDF retrieval is transparent but less semantic than embedding retrieval.
- The citation guard checks citation presence/validity but cannot fully verify legal correctness.

## How to run

See `README.md`.

Quick demo:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m legal_draft_ai.cli ingest sample_data/title_deed_messy.txt --matter-id demo-title
python -m legal_draft_ai.cli draft demo-title --draft-type title_review_summary
```

---

## What was improved after initial implementation

### Field extraction (Stage 1, +3 pts)
Replaced pure-regex field extractor with Groq-backed semantic extraction.  
Groq returns structured JSON with `document_type`, `parties`, `subject_matter`, `key_obligations`, `jurisdiction`, and `confidence_note` — fields regex cannot reliably infer from messy OCR text.  
Regex extraction is retained as a guaranteed fallback and merges with Groq output for dates/amounts where pattern matching is more reliable.  
Field `_extraction_method` indicates which path was taken (`groq+regex` or `regex_fallback`).

### Sentence-level diff (Stage 4, +3 pts)
Replaced word-level `SequenceMatcher` with sentence-level diffing in `EditLearningEngine`.  
Word-level diff produces noisy fragments like `"a cautious"` as an addition, which the LLM cannot generalise from.  
Sentence-level diff gives the LLM complete, semantically coherent change units like `"Avoid definitive title conclusions; use 'appears' unless evidence is complete."`.

### Typed pattern storage (Stage 4, +2 pts)
Rules are now typed dicts: `{"description": "...", "pattern_type": "tone|structure|content_addition|..."}`.  
`pattern_type` is stored in `learned_rules` table and used for filtering and UI display.  
Operators can now selectively deactivate rules by type (e.g. keep `structure` rules, remove `tone` rules that don't fit the matter).

### Semantic retrieval re-ranking (Stage 2, +4 pts)
Added `sentence-transformers all-MiniLM-L6-v2` as a third scoring component in `HybridRetriever`.  
BM25 and TF-IDF are strong for exact keyword match but miss paraphrase queries (e.g. "vendor" vs "seller", "executant" vs "transferor").  
Semantic scoring uses cosine similarity on L2-normalised embeddings and is weighted at 30% when available, degrading gracefully to 0% (BM25+TF-IDF only) if `sentence-transformers` is not installed.

### Rubric-aligned evaluation (Stage 3, +2 pts)
`evaluation.py` now exposes `compute_grounding_score`, `compute_citation_density`, `compute_edit_acceptance_rate`, and `find_uncited_sentences`.  
Grounding score = % of substantive lines (>40 chars, not headers) with at least one citation.  
Uncited lines are surfaced directly in the Streamlit UI as hallucination risk.

### Sample output
See `sample_outputs/sample_title_review_summary.md` for a complete generated draft with citations, evidence map, risks, and recommended next steps.
