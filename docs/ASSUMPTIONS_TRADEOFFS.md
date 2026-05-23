# Assumptions and Tradeoffs

## Assumptions

1. The system is for internal first-pass drafting, not final legal advice.
2. Operators will review drafts before use.
3. Source documents can be noisy, incomplete, handwritten, or partially illegible.
4. The safest behavior is to flag uncertainty rather than guess.
5. Free/open-source tools are preferred; Groq is optional.
6. Sample documents may be synthetic for demonstration.

## Tradeoffs

### OCR quality vs simplicity

Tesseract is free and easy to run locally, but it may perform poorly on heavy handwriting or very low-resolution scans. The system handles this by:

- page-level confidence scoring,
- OCR warnings,
- `[UNCLEAR]` markers,
- not making unsupported claims.

A production setup could add a stronger OCR engine later.

### Local lexical retrieval vs embeddings

BM25 + TF-IDF is transparent and free. It may miss deep semantic matches. The upside is that it is inspectable, fast, and simple to evaluate. Optional sentence-transformer embeddings can be added later.

### LLM fallback

Groq improves fluency, but the deterministic fallback ensures the project works even with no API key. This is important for free-service reliability.

### Conservative field extraction

Regex extraction is limited but predictable. The system avoids overclaiming fields when the source is unclear.

### Edit learning without fine-tuning

The project does not fine-tune a model. Instead, it learns reusable drafting rules from edits and injects them into future prompts/templates. This is cheaper, safer, and easier to inspect.

## Scope choices

Included:

- OCR/document extraction,
- structured fields,
- retrieval,
- grounded drafting,
- edit learning,
- API,
- UI,
- tests,
- sample inputs/outputs,
- Docker.

Not included:

- legal correctness validation,
- production authentication,
- human identity management,
- paid OCR,
- paid vector DB,
- full model fine-tuning.
