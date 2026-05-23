from __future__ import annotations

import difflib
import json
import logging
import re
from typing import Any

from .database import Database
from .llm import LLMClient
from .utils import normalize_whitespace

logger = logging.getLogger(__name__)


class EditLearningEngine:
    def __init__(self, db: Database, llm: LLMClient | None = None):
        self.db = db
        self.llm = llm or LLMClient()

    def capture_and_learn(
        self,
        matter_id: str,
        original_draft: str,
        edited_draft: str,
        draft_id: int | None = None,
        operator_id: str | None = None,
        draft_type: str | None = None,
    ) -> dict[str, Any]:
        diff_summary = self._diff_summary(original_draft, edited_draft)
        edit_id = self.db.save_operator_edit(
            matter_id=matter_id,
            draft_id=draft_id,
            operator_id=operator_id,
            original_draft=original_draft,
            edited_draft=edited_draft,
            diff_summary=diff_summary,
        )

        rules = self._learn_rules(original_draft, edited_draft, diff_summary, draft_type)
        for rule in rules:
            self.db.upsert_rule(rule, scope="global", draft_type=draft_type, source_edit_id=edit_id)

        return {
            "edit_id": edit_id,
            "rules_learned": [r["description"] if isinstance(r, dict) else r for r in rules],
            "rules_typed": rules,
            "diff_summary": diff_summary,
        }

    # ── Diff ──────────────────────────────────────────────────────────────────

    def _diff_summary(self, original: str, edited: str) -> dict[str, Any]:
        """
        Sentence-level diff — gives the LLM semantically coherent change units
        instead of noisy word fragments from word-level splitting.
        """
        orig_sents = self._split_sentences(original)
        edit_sents = self._split_sentences(edited)
        matcher = difflib.SequenceMatcher(None, orig_sents, edit_sents, autojunk=False)

        additions: list[str] = []
        deletions: list[str] = []
        replacements: list[dict[str, str]] = []

        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "insert":
                additions.extend(edit_sents[j1:j2])
            elif tag == "delete":
                deletions.extend(orig_sents[i1:i2])
            elif tag == "replace":
                pairs = list(zip(orig_sents[i1:i2], edit_sents[j1:j2]))
                for o, e in pairs:
                    replacements.append({"from": o, "to": e})
                # Unpaired sentences go into add/delete
                diff = (i2 - i1) - (j2 - j1)
                if diff > 0:
                    deletions.extend(orig_sents[i2 - diff:i2])
                elif diff < 0:
                    additions.extend(edit_sents[j2 + diff:j2])

        unchanged_ratio = matcher.ratio()
        change_type = (
            "minor_edit" if unchanged_ratio > 0.92
            else "moderate_edit" if unchanged_ratio > 0.65
            else "substantial_rewrite"
        )

        return {
            "change_type": change_type,
            "unchanged_ratio": round(unchanged_ratio, 3),
            "original_sentence_count": len(orig_sents),
            "edited_sentence_count": len(edit_sents),
            "additions": additions[:12],
            "deletions": deletions[:12],
            "replacements": replacements[:10],
        }

    def _split_sentences(self, text: str) -> list[str]:
        """Sentence splitter that respects common legal abbreviations."""
        protected = re.sub(
            r'\b(Mr|Mrs|Ms|Dr|Sr|Jr|vs|etc|Art|Sec|para|no|viz|i\.e|e\.g)\.',
            lambda m: m.group(0).replace('.', '<!DOT!>'),
            text, flags=re.IGNORECASE,
        )
        parts = re.split(r'(?<=[.!?])\s+(?=[A-Z\[\(#])', protected)
        return [p.replace('<!DOT!>', '.').strip() for p in parts if p.strip() and len(p.strip()) > 8]

    # ── Rule learning ─────────────────────────────────────────────────────────

    def _learn_rules(
        self,
        original: str,
        edited: str,
        diff_summary: dict[str, Any],
        draft_type: str | None,
    ) -> list[dict[str, str]]:
        """Merge LLM semantic rules + deterministic heuristic rules into typed dicts."""
        semantic = self._llm_rules(original, edited, diff_summary)
        heuristic = self._heuristic_rules(original, edited, diff_summary)

        merged: list[dict[str, str]] = []
        seen: set[str] = set()
        for rule in semantic + heuristic:
            if isinstance(rule, str):
                rule = {"description": rule, "pattern_type": "other"}
            desc = normalize_whitespace(rule.get("description", "").rstrip(".") + ".")
            if len(desc) < 15 or desc.lower() in seen:
                continue
            seen.add(desc.lower())
            merged.append({"description": desc, "pattern_type": rule.get("pattern_type", "other")})
            if len(merged) >= 8:
                break
        return merged

    def _llm_rules(self, original: str, edited: str, diff_summary: dict[str, Any]) -> list[dict]:
        if not self.llm.available:
            return []

        system = (
            "You extract reusable drafting rules from operator edits to legal documents. "
            "Return ONLY a JSON array — no markdown fences. Each item must have: "
            '{"pattern_type": "tone|structure|content_addition|content_removal|format|specificity|other", '
            '"description": "one clear actionable instruction for future drafts"}. '
            "Rules must generalise across documents — no document-specific facts or names."
        )
        user = (
            f"Original draft (first 2500 chars):\n{original[:2500]}\n\n"
            f"Edited draft (first 2500 chars):\n{edited[:2500]}\n\n"
            f"Diff summary (sentence-level):\n{json.dumps(diff_summary, indent=2)}\n\n"
            "Extract 3-6 reusable rules. Return a JSON array only."
        )
        resp = self.llm.generate(system, user, temperature=0.0)
        if not resp.text:
            return []

        raw = re.sub(r"^```(?:json)?", "", resp.text.strip(), flags=re.MULTILINE)
        raw = re.sub(r"```$", "", raw, flags=re.MULTILINE).strip()
        try:
            rules = json.loads(raw)
            if isinstance(rules, list):
                return [r for r in rules if isinstance(r, dict) and r.get("description")]
        except Exception:
            # Graceful fallback: treat each non-empty line as a plain rule
            return [
                {"description": line.strip(" -•\t"), "pattern_type": "other"}
                for line in resp.text.splitlines()
                if line.strip(" -•\t") and len(line.strip()) > 10
            ][:6]
        return []

    def _heuristic_rules(self, original: str, edited: str, diff_summary: dict[str, Any]) -> list[dict]:
        """Deterministic rule extraction — works without Groq."""
        rules: list[dict] = []
        orig_len = len(original.split())
        edit_len = len(edited.split())

        # Length-based tone rules
        if edit_len < orig_len * 0.82:
            rules.append({"description": "Prefer concise drafts — remove padding when evidence is straightforward.", "pattern_type": "tone"})
        elif edit_len > orig_len * 1.18:
            rules.append({"description": "Add more explanatory context and review notes in future drafts.", "pattern_type": "content_addition"})

        # Section/keyword-based rules
        edited_lower = edited.lower()
        signal_map = {
            "risk":        ("Include a clear Risks / Unclear Points section.", "structure"),
            "next step":   ("Always include practical next steps after the evidence summary.", "structure"),
            "missing":     ("Explicitly list missing documents or information.", "content_addition"),
            "not found":   ("Use 'Not found in provided documents' for absent facts rather than omitting them.", "specificity"),
            "verify":      ("Use cautious verification language for facts that require operator confirmation.", "tone"),
            "ocr":         ("Flag OCR uncertainty and require manual verification when extraction confidence is low.", "content_addition"),
            "encumbrance": ("Include encumbrance and mutation status when processing title documents.", "content_addition"),
            "cautious":    ("Avoid definitive conclusions — use cautious language throughout.", "tone"),
        }
        for token, (desc, ptype) in signal_map.items():
            if token in edited_lower and token not in original.lower():
                rules.append({"description": desc, "pattern_type": ptype})

        # Replacement-based style rules
        for repl in diff_summary.get("replacements", [])[:10]:
            old = normalize_whitespace(repl.get("from", ""))
            new = normalize_whitespace(repl.get("to", ""))
            if not old or not new or len(old) > 200:
                continue
            if re.search(r'\bwill\b', old, re.I) and re.search(r'\bmay\b', new, re.I):
                rules.append({"description": "Prefer cautious modal verbs ('may', 'appears') over definitive ones ('will', 'is clear').", "pattern_type": "tone"})
            if "clear title" in old.lower() and "appears" in new.lower():
                rules.append({"description": "Avoid definitive title conclusions; qualify with 'appears' unless full chain-of-title is present.", "pattern_type": "specificity"})

        # New section headings added by operator
        new_headings = set(re.findall(r"(?m)^#{1,3}\s+(.+)$", edited))
        old_headings = set(re.findall(r"(?m)^#{1,3}\s+(.+)$", original))
        for heading in sorted(new_headings - old_headings):
            if len(heading) < 80:
                rules.append({"description": f"Consider including a '{heading}' section when relevant.", "pattern_type": "structure"})

        return rules[:8]
