# Evaluation Approach and Results

## Rubric alignment

The assessment rubric has six areas:

1. Document Processing — 25 points
2. Retrieval and Grounding — 25 points
3. Draft Quality — 10 points
4. Improvement from Edits — 25 points
5. Code Quality and System Design — 10 points
6. Documentation and Clarity — 5 points

## How to run

```bash
python -m legal_draft_ai.evaluation
```

## Metrics

### 1. Extraction coverage

Checks whether each sample file produces:

- at least one page,
- non-empty extracted text,
- structured fields,
- extraction warnings where expected.

### 2. Retrieval recall

Uses synthetic queries with expected terms.

Example:

```json
{
  "query": "seller purchaser property consideration",
  "expected_terms": ["seller", "purchaser", "consideration"]
}
```

A retrieval hit occurs when the top-k evidence contains expected terms.

### 3. Groundedness

Checks generated drafts for:

- citation coverage,
- invalid citation count,
- presence of unsupported warning section when evidence is weak.

### 4. Edit-loop improvement

Simulates an operator edit and checks that:

- edit is stored,
- at least one reusable rule is learned,
- future draft prompt/template includes the learned rule.

## Expected sample result

On the included synthetic files, a normal run should produce approximately:

```text
extraction_coverage: pass
retrieval_recall_at_5: 0.80+
citation_coverage: 0.80+
invalid_citation_count: 0
edit_rules_learned: >= 1
```

Exact scores vary depending on whether Groq is enabled and whether OCR is available.

## Manual reviewer checklist

- Upload a searchable PDF and confirm digital extraction.
- Upload an image/scanned PDF and confirm OCR or warning.
- Generate a title review summary and inspect citations.
- Edit the draft, save it, and generate another draft.
- Confirm learned rules are shown and applied.
