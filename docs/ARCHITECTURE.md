# Architecture Overview

## Goal

Build a grounded document-understanding and drafting workflow for messy legal-style documents.

The system is not trying to be a lawyer. It is trying to be a careful internal assistant that:

1. extracts text and fields,
2. retrieves relevant source passages,
3. drafts only from retrieved evidence,
4. exposes citations,
5. learns from operator edits.

## High-level flow

```text
Upload files
   ↓
DocumentProcessor
   ├─ PDF text extraction
   ├─ OCR fallback for scanned pages
   ├─ image preprocessing
   ├─ page-level confidence/warnings
   └─ structured field extraction
   ↓
Chunker
   └─ page-aware overlapping chunks
   ↓
SQLite Store
   ├─ documents
   ├─ pages
   ├─ chunks
   ├─ drafts
   ├─ operator edits
   └─ learned rules
   ↓
HybridRetriever
   ├─ BM25 lexical score
   ├─ TF-IDF cosine score
   └─ metadata/citation output
   ↓
GroundedDrafter
   ├─ Groq prompt when key exists
   ├─ deterministic template fallback
   ├─ citation validation
   └─ unsupported-content guard
   ↓
Operator review
   ↓
EditLearningEngine
   ├─ diff extraction
   ├─ reusable style/content rules
   ├─ support/confidence tracking
   └─ future prompt/template injection
```

## Components

### DocumentProcessor

Handles input variability:

- searchable PDFs,
- scanned PDFs,
- mixed PDFs,
- images,
- text files,
- DOCX files.

It records extraction method per page:

- `digital_text`,
- `ocr`,
- `digital_text_plus_ocr`,
- `failed`.

It also records warnings such as:

- low OCR confidence,
- unreadable page,
- OCR unavailable,
- encrypted PDF,
- unsupported file extension.

### Structured field extraction

A regex-based extractor identifies common legal-style fields:

- parties,
- dates,
- amounts,
- document type,
- case/reference numbers,
- property/schedule information,
- notice deadlines.

This is intentionally conservative. If a field is unclear, the system does not invent it.

### Retrieval

Retrieval is local and free:

- custom BM25,
- scikit-learn TF-IDF,
- weighted hybrid score.

Each returned evidence item contains:

```json
{
  "citation_id": "D1:p2:c004",
  "document_id": 1,
  "filename": "title_deed.pdf",
  "page_number": 2,
  "chunk_id": 4,
  "score": 0.81,
  "text": "..."
}
```

### Drafting

The drafter receives:

- task instruction,
- draft type,
- retrieved evidence,
- extracted fields,
- learned operator rules.

When Groq is available, the prompt forces citation use and instructs the model not to use unsupported claims. When Groq is unavailable or fails, a deterministic template creates a grounded draft from retrieved evidence.

### Citation guard

The guard checks:

- citation IDs are valid,
- factual bullets include citations,
- unsupported lines are flagged for review.

It cannot prove full factual correctness, but it prevents obvious unsupported output from silently passing.

### Edit learning

When an operator edits a draft, the system stores:

- original draft,
- edited draft,
- word-level diff summary,
- reusable rules,
- confidence/support count.

Future drafts load high-confidence rules and apply them as drafting preferences.

Examples of learned rules:

- "Prefer concise risk bullets over long paragraphs."
- "Add a missing-documents section when source documents mention pending registration."
- "Use cautious language when OCR confidence is low."
- "Avoid saying ownership is clear unless chain-of-title evidence is explicit."

## Why SQLite

SQLite is free, portable, easy to review, and enough for an intern assignment/prototype. A production system could move the same schema to Postgres.

## Why not a paid vector database

The assessment focuses on system design and grounding, not vector database spend. BM25 + TF-IDF gives transparent and inspectable retrieval. Optional embeddings can be added later.
