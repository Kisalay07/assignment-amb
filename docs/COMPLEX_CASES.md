# Complex Case Handling

This document lists difficult scenarios and how the system handles them.

## 1. Scanned PDF with no embedded text

Behavior:

- Render each PDF page using PyMuPDF.
- Preprocess image using grayscale, denoise, resize, and adaptive thresholding.
- Run Tesseract OCR.
- Store page-level confidence.
- If confidence is low, add warnings and avoid strong conclusions.

## 2. Mixed searchable + scanned PDF

Behavior:

- If embedded text is usable, use it.
- If embedded text is sparse, run OCR fallback.
- Mark extraction method as `digital_text`, `ocr`, or `digital_text_plus_ocr`.

## 3. Tesseract not installed

Behavior:

- Searchable PDFs/TXT/DOCX still work.
- Images and scanned pages are marked with OCR unavailable warnings.
- Drafts do not invent facts from unreadable pages.

## 4. Low-resolution images

Behavior:

- Upscale small images before OCR.
- Apply denoising and adaptive thresholding.
- Add low-confidence warning if OCR confidence is weak.

## 5. Handwritten or partially illegible notes

Behavior:

- Tesseract may produce low confidence or `[UNCLEAR]` tokens.
- The draft includes manual review warnings.
- The system does not treat unclear text as reliable fact.

## 6. Missing key evidence

Behavior:

- Retrieval may return no evidence or weak evidence.
- Draft output says "Not found in provided documents" or "Needs operator review."
- Unsupported facts are not fabricated.

## 7. LLM hallucination risk

Behavior:

- Prompt requires citation on factual statements.
- Citation guard removes invalid citations.
- Bullets without citations are marked `[Needs source review]`.
- Deterministic fallback is available.

## 8. Duplicate uploads

Behavior:

- Each file is hashed with SHA-256.
- Re-ingesting the same file for the same matter updates previous extracted pages/chunks instead of creating duplicate evidence.

## 9. Operator edits are minor

Behavior:

- Edit engine stores the edit.
- If no reusable rule can be inferred, only minimal/no rules are learned.
- Rules require meaningful patterns before affecting future drafts.

## 10. Groq outage or missing API key

Behavior:

- The system automatically falls back to local deterministic drafting.
- The draft remains grounded and cited.
