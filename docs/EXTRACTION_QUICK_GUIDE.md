# Quick Reference: Document Processing

## Processing a Messy Document

### Basic Usage

```python
from pathlib import Path
from src.legal_draft_ai.document_processor import DocumentProcessor

processor = DocumentProcessor()

# Process any document type
result = processor.process(
    file_path=Path("document.pdf"),  # or .jpg, .txt, .docx, .tif, etc.
    matter_id="MATTER_001",
    original_name="Sale Deed"
)

# Access extracted data
print(result.pages)                    # List of PageExtraction objects
print(result.structured_fields)        # Structured field data
print(result.warnings)                 # Any processing warnings
```

### Understanding Output

```python
# ProcessedDocument contains:
{
    "matter_id": "MATTER_001",
    "filename": "sale_deed",
    "file_hash": "abc123...",
    "mime_type": "application/pdf",
    "pages": [
        PageExtraction(
            page_number=1,
            text="...",                           # Extracted text
            method="ocr|digital_text|hybrid",    # Extraction method
            confidence=0.95,                      # OCR confidence
            warnings=[]                           # Page-level warnings
        )
    ],
    "structured_fields": {
        "document_type": "sale_deed",
        "parties": [
            {"role": "seller", "name": "John Doe"},
            {"role": "purchaser", "name": "Jane Smith"}
        ],
        "dates": ["15/06/2024", "20/06/2024"],
        "amounts": [
            {"value": "Rs. 25,00,000", "context": "consideration"}
        ],
        "property_mentions": [
            {
                "type": "plot",
                "identifier": "42",
                "location": "New Road, Mumbai"
            }
        ],
        "case_or_reference_numbers": ["REG-2024-458"],
        "notice_deadlines": ["15 days"],
        "keywords": ["sale", "deed", "property"]
    },
    "warnings": ["Low OCR confidence on page 1"]
}
```

## Handling Different Document Types

### 1. PDFs (Scanned)
```python
# System automatically detects if searchable or scanned
# Scanned PDFs undergo OCR preprocessing:
# - Upscaling (2-4x for low-res)
# - CLAHE contrast enhancement
# - Bilateral filtering for noise
# - Adaptive thresholding
# - Multiple PSM modes tried
```

### 2. Images (JPG, PNG, TIF)
```python
# Direct OCR preprocessing applied
# Best results with:
# - Resolution >= 300 DPI (preferably 400+)
# - Good contrast (dark text on light background)
# - Minimal rotation/skew
```

### 3. Text Files (TXT, MD)
```python
# Direct text extraction with minimal preprocessing
# Field extraction runs on raw text
```

### 4. DOCX Files
```python
# Paragraphs and tables extracted
# Text formatting preserved where possible
```

## Handling Low-Confidence/Unclear Text

### Interpreting [UNCLEAR] Tags

```
"text": "The seller [UNCLEAR] that property is..."
         ^^^^^^^^^^^^^^^
         OCR confidence < 25% for this word

# System still provides:
- All extracted structured fields
- Page-level confidence score
- Warnings flag for uncertain content
```

### Confidence Scores

```python
# Per-page confidence
if page.confidence < 0.6:
    warnings.append(f"Page {page.page_number}: Low OCR confidence")

# Document-level guidance
avg_confidence = sum(p.confidence for p in pages) / len(pages)
if avg_confidence < 0.7:
    print("⚠️ Document quality is poor - manual review recommended")
```

## Extraction Methods

The system tries these methods in order:

1. **Groq + Regex Hybrid** (best)
   - Semantic understanding from Groq
   - Structured patterns from regex
   - Only if `GROQ_API_KEY` set

2. **Regex Fallback** (always available)
   - Pure pattern matching
   - No API dependency
   - Fast and reliable for structured data

3. **Groq Alone** (if Regex fails)
   - Semantic extraction only
   - Less reliable for structured fields

## Configuration

### Environment Variables

```bash
# Required: Tesseract OCR system dependency
TESSERACT_PATH=/usr/bin/tesseract  # Optional, auto-detected

# Optional: For semantic extraction
GROQ_API_KEY=<your-api-key>
GROQ_MODEL=mixtral-8x7b-32768      # or similar

# OCR Settings
MIN_OCR_CONFIDENCE=60               # Accept text with >= 60% confidence
```

### Python Config

```python
from src.legal_draft_ai.config import settings

settings.min_ocr_confidence = 60     # Threshold for low-confidence warnings
settings.groq_api_key = "..."        # If using semantic extraction
settings.groq_model = "mixtral-8x7b-32768"
```

## Common Issues & Solutions

### Issue: No text extracted from PDF
**Causes:**
- PDF is encrypted and password-protected
- Document is purely handwritten
- OCR failed due to very poor quality

**Solution:**
- Check `result.warnings` for specific error
- Try increasing image resolution settings
- Manual transcription may be needed

### Issue: Low confidence words scattered in output
**Expected Behavior:**
- This is normal for noisy/scanned documents
- [UNCLEAR] tags help identify uncertain regions
- Structured fields are still extracted

**Handling:**
```python
for page in result.pages:
    if "[UNCLEAR]" in page.text:
        print(f"Page {page.page_number} has {page.text.count('[UNCLEAR]')} unclear words")
        print(f"Confidence: {page.confidence:.1%}")
```

### Issue: Wrong document type detected
**Solution:**
```python
# Field extractor uses regex keyword matching + Groq semantic
# Document type detection is greedy first-match:
# - sale_deed: looks for "sale deed", "vendor", "purchaser"
# - lease: looks for "lease", "lessor", "lessee"
# - legal_notice: looks for "legal notice", "reply within"
# - court_order: looks for "court", "petition"
# - title_record: looks for "survey", "khata", "khasra"
# - agreement: looks for "agreement"

# If uncertain, check regex patterns or provide explicit document type
```

## Best Practices

1. **Set appropriate MIN_OCR_CONFIDENCE**
   - 50-60: Accept more text, risk lower quality
   - 70-80: Balance quality and coverage
   - 90+: Only accept high-confidence text

2. **Check warnings before downstream processing**
   ```python
   if result.warnings:
       logger.warning(f"Document had issues: {result.warnings}")
       # Flag for manual review or special handling
   ```

3. **Validate structured fields**
   ```python
   if not result.structured_fields["parties"]:
       logger.warning("No parties extracted - may need manual input")
   ```

4. **Log extraction method for diagnostics**
   ```python
   method = result.structured_fields.get("_extraction_method")
   print(f"Used extraction method: {method}")  # For debugging
   ```

## Performance Characteristics

| Document Type | Processing Time | Quality | Notes |
|---|---|---|---|
| Searchable PDF | 1-2s | High | No OCR needed |
| Scanned PDF | 5-30s | High | OCR preprocessing |
| Image (300 DPI) | 3-10s | High | Full preprocessing |
| Image (100 DPI) | 3-10s | Medium | Upscaling applied |
| TXT/DOCX | <1s | High | Minimal processing |
| Noisy/Messy | 10-45s | Medium | Maximum preprocessing |

---

**For more details, see:**
- [EXTRACTION_IMPROVEMENTS.md](EXTRACTION_IMPROVEMENTS.md) - Technical deep dive
- [ARCHITECTURE.md](ARCHITECTURE.md) - System architecture
- test_field_extractor.py - Test examples
