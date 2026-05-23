# Ambitio Legal Drafting AI — 

This project is a practical implementation of the Ambitio AI Intern Assessment: ingest messy legal-style documents, extract usable content, retrieve grounded evidence, generate first-pass legal-style drafts, and improve future drafts from operator edits.

The project uses free/open-source components by default and only uses Groq when a `GROQ_API_KEY` is provided. Without Groq, it still works through deterministic grounded templates.

## What it builds

A local AI workflow that can:

1. Process messy documents:
   - searchable PDFs,
   - scanned PDFs,
   - low-resolution images,
   - TXT/DOCX files,
   - partially unclear OCR output,
   - multiple documents per matter.

2. Extract structured data:
   - parties,
   - dates,
   - property identifiers,
   - document types,
   - amounts,
   - case/notice/reference numbers,
   - page-level OCR confidence and extraction warnings.

3. Retrieve source evidence:
   - hybrid BM25 + TF-IDF retrieval,
   - chunk-level citations,
   - evidence inspection by document/page/chunk.

4. Generate grounded drafts:
   - title review summary,
   - case fact summary,
   - notice-related summary,
   - document checklist,
   - first-pass internal memo.

5. Improve from operator edits:
   - saves default draft and edited draft,
   - computes reusable edit patterns,
   - stores style/content rules,
   - injects learned rules into future drafts.

## Free services / tools used

| Layer | Default free component | Optional free-tier component |
|---|---|---|
| OCR | Tesseract OCR via `pytesseract` | none |
| PDF parsing | PyMuPDF | none |
| Retrieval | scikit-learn TF-IDF + custom BM25 | none |
| Database | SQLite | none |
| API | FastAPI | none |
| UI | Streamlit | none |
| LLM | deterministic local fallback | Groq API free tier |

No paid vector database, paid OCR API, or paid LLM is required.

## Project structure

```text
ambitio_legal_drafting_ai/
├── src/legal_draft_ai/
│   ├── api.py                 # FastAPI endpoints
│   ├── cli.py                 # CLI commands
│   ├── config.py              # Settings
│   ├── database.py            # SQLite persistence
│   ├── document_processor.py  # PDF/image/text/DOCX extraction + OCR
│   ├── chunking.py            # Evidence chunking
│   ├── field_extractor.py     # Structured field extraction
│   ├── retrieval.py           # BM25 + TF-IDF retriever
│   ├── llm.py                 # Groq client + local fallback
│   ├── drafting.py            # Grounded draft generation + citation guard
│   ├── edit_learning.py       # Learn reusable patterns from edits
│   ├── evaluation.py          # Evaluation helpers
│   └── service.py             # End-to-end orchestration
├── ui/streamlit_app.py        # Simple operator UI
├── sample_data/               # Synthetic messy legal-style inputs
├── sample_outputs/            # Example outputs
├── tests/                     # Unit tests
├── docs/                      # Architecture and tradeoffs
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Quick start

### 1. Install system OCR dependency

Tesseract is free and open source.

#### Ubuntu/Debian

```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr poppler-utils
```

#### macOS

```bash
brew install tesseract
```

#### Windows

Install Tesseract from the UB Mannheim Windows build, then add the install folder to PATH.

If Tesseract is not installed, the app still extracts text from searchable PDFs, TXT, and DOCX files. Scanned PDFs/images will be marked with OCR unavailable warnings.

### 2. Create Python environment

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Optional Groq setup

The system works without Groq. For better drafting and edit-rule extraction, add:

```bash
cp .env.example .env
# edit .env and add GROQ_API_KEY
```

Example:

```bash
GROQ_API_KEY=gsk_xxxxxxxxx
GROQ_MODEL=llama-3.1-8b-instant
```

### 4. Run the API

```bash
uvicorn legal_draft_ai.api:app --reload --host 0.0.0.0 --port 8000
```

Open:

```text
http://localhost:8000/docs
```

### 5. Run the Streamlit UI

```bash
streamlit run ui/streamlit_app.py
```

### 6. Run a sample from CLI

```bash
python -m legal_draft_ai.cli ingest sample_data/title_deed_messy.txt --matter-id demo-title
python -m legal_draft_ai.cli draft demo-title --draft-type title_review_summary
python -m legal_draft_ai.cli query demo-title "seller purchaser property consideration"
```

## API endpoints

### Health

```bash
curl http://localhost:8000/health
```

### Ingest document

```bash
curl -X POST "http://localhost:8000/ingest?matter_id=demo-title" \
  -F "files=@sample_data/title_deed_messy.txt"
```

### Generate grounded draft

```bash
curl -X POST "http://localhost:8000/draft" \
  -H "Content-Type: application/json" \
  -d '{
    "matter_id": "demo-title",
    "draft_type": "title_review_summary",
    "task_instruction": "Prepare a cautious internal title review summary."
  }'
```

### Query evidence

```bash
curl -X POST "http://localhost:8000/query" \
  -H "Content-Type: application/json" \
  -d '{
    "matter_id": "demo-title",
    "query": "property seller purchaser consideration",
    "top_k": 5
  }'
```

### Save operator edit and learn from it

```bash
curl -X POST "http://localhost:8000/edits" \
  -H "Content-Type: application/json" \
  -d '{
    "matter_id": "demo-title",
    "draft_id": 1,
    "original_draft": "original text here",
    "edited_draft": "operator edited text here",
    "operator_id": "reviewer-1"
  }'
```

## Grounding design

Every evidence chunk is stored with:

```text
document_id, filename, page_number, chunk_id, text, extraction_method, confidence
```

Draft output cites facts using evidence IDs such as:

```text
[D2:p3:c014]
```

The citation guard checks that every citation refers to retrieved evidence and that factual sections contain citation markers. Unsupported content is moved to a "Needs Review" section instead of being presented as verified fact.

## Complex case handling

The system includes defensive handling for:

- encrypted/unreadable PDFs,
- empty files,
- OCR unavailable,
- low OCR confidence,
- mixed searchable and scanned pages,
- rotated pages where Tesseract orientation detection is available,
- partially illegible text,
- duplicate files by SHA-256 hash,
- large documents via chunking and page-level processing,
- unsupported file types,
- missing citations in LLM output,
- invalid citation IDs,
- Groq outage/rate-limit fallback,
- operator edits that are too small to learn from,
- future drafts with learned style rules.

## Evaluation approach

Run:

```bash
python -m legal_draft_ai.evaluation
```

The evaluator reports:

- extraction coverage,
- retrieval recall over synthetic questions,
- citation coverage,
- invalid citation count,
- edit-loop improvement proxy.

See `docs/EVALUATION.md` for details.

## Docker

```bash
docker compose up --build
```

This starts the FastAPI server at port `8000`.

## Notes for reviewers

The project intentionally favors groundedness over fluent unsupported generation. If there is not enough evidence, the output says so and asks for review instead of hallucinating.
