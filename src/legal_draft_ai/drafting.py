from __future__ import annotations

import json
import re
from typing import Any

from .database import Database
from .llm import LLMClient
from .models import DraftResult, DraftType, Evidence
from .retrieval import HybridRetriever
from .utils import sentence_split, truncate_middle


CITATION_RE = re.compile(r"\[D\d+:p\d+:c\d{3}\]")


DRAFT_TITLES = {
    "title_review_summary": "Title Review Summary",
    "case_fact_summary": "Case Fact Summary",
    "notice_summary": "Notice-Related Summary",
    "document_checklist": "Document Checklist",
    "internal_memo": "First-Pass Internal Memo",
}


DEFAULT_TASKS = {
    "title_review_summary": "Prepare a cautious internal title review summary using only the provided evidence.",
    "case_fact_summary": "Prepare a concise case fact summary using only the provided evidence.",
    "notice_summary": "Prepare a notice-related summary including sender, recipient, demands, deadlines, and risks if present.",
    "document_checklist": "Prepare a document checklist of available documents, missing items, and review notes.",
    "internal_memo": "Prepare a first-pass internal memo with facts, issues, evidence, risks, and next steps.",
}


class GroundedDrafter:
    def __init__(self, db: Database, retriever: HybridRetriever | None = None, llm: LLMClient | None = None):
        self.db = db
        self.retriever = retriever or HybridRetriever(db)
        self.llm = llm or LLMClient()

    def generate_draft(
        self,
        matter_id: str,
        draft_type: DraftType = "internal_memo",
        task_instruction: str | None = None,
        top_k: int = 8,
        save: bool = True,
    ) -> DraftResult:
        task = task_instruction or DEFAULT_TASKS[draft_type]
        query = self._query_for_draft_type(draft_type, task)
        evidence = self.retriever.retrieve(matter_id, query, top_k=top_k, draft_type=draft_type)
        fields = self.db.get_structured_fields(matter_id)
        warnings = self.db.get_matter_warnings(matter_id)
        learned_rules = self.db.get_active_rules(draft_type=draft_type)

        if not evidence:
            draft = self._empty_evidence_draft(matter_id, draft_type, warnings)
            draft_id = self.db.save_draft(matter_id, draft_type, task, draft, [], warnings, learned_rules) if save else None
            return DraftResult(draft_id, matter_id, draft_type, draft, [], warnings, learned_rules)

        response = self.llm.generate(
            system_prompt=self._system_prompt(),
            user_prompt=self._user_prompt(draft_type, task, evidence, fields, warnings, learned_rules),
            temperature=0.1,
        )

        if response.text:
            draft = response.text
        else:
            warnings.append(f"LLM unavailable or failed; used deterministic fallback. Reason: {response.error}")
            draft = self._template_draft(draft_type, task, evidence, fields, warnings, learned_rules)

        draft, guard_warnings = self._validate_and_repair_citations(draft, evidence)
        warnings.extend(guard_warnings)

        draft_id = self.db.save_draft(matter_id, draft_type, task, draft, evidence, warnings, learned_rules) if save else None
        return DraftResult(draft_id, matter_id, draft_type, draft, evidence, warnings, learned_rules)

    def _query_for_draft_type(self, draft_type: str, task: str) -> str:
        base = {
            "title_review_summary": "title chain ownership property seller purchaser consideration registration encumbrance risk",
            "case_fact_summary": "facts chronology parties dispute claim court order issue",
            "notice_summary": "notice sender recipient demand deadline breach reply amount action",
            "document_checklist": "document available missing required annexure proof certificate registration",
            "internal_memo": "facts issue risk recommendation next steps evidence uncertainty",
        }[draft_type]
        return f"{task} {base}"

    def _system_prompt(self) -> str:
        return (
            "You are a cautious legal operations drafting assistant. "
            "You do not provide legal advice. You only draft from provided evidence. "
            "Every factual statement must include a citation like [D1:p2:c003]. "
            "If evidence is missing or unclear, say 'Not found in provided documents' or 'Needs operator review'. "
            "Do not invent names, dates, amounts, legal conclusions, or document status. "
            "Use concise headings and practical internal-review language."
        )

    def _user_prompt(
        self,
        draft_type: str,
        task: str,
        evidence: list[Evidence],
        fields: dict[str, Any],
        warnings: list[str],
        learned_rules: list[str],
    ) -> str:
        evidence_payload = [e.compact(max_chars=1400) for e in evidence]
        payload = {
            "draft_type": draft_type,
            "task": task,
            "structured_fields": fields,
            "document_warnings": warnings,
            "learned_operator_rules": learned_rules,
            "evidence": evidence_payload,
        }
        return (
            "Create the requested draft in Markdown.\n\n"
            "Mandatory output sections:\n"
            "1. Executive Summary\n"
            "2. Key Facts From Evidence\n"
            "3. Issues / Risks / Unclear Points\n"
            "4. Recommended Next Steps\n"
            "5. Evidence Map\n\n"
            "Grounding rules:\n"
            "- Every factual bullet must include at least one provided citation_id.\n"
            "- Use only citation IDs present in evidence.\n"
            "- Do not cite the structured_fields unless the fact is also supported by evidence.\n"
            "- If OCR confidence is low, include a review warning.\n\n"
            f"Input JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
        )

    def _template_draft(
        self,
        draft_type: str,
        task: str,
        evidence: list[Evidence],
        fields: dict[str, Any],
        warnings: list[str],
        learned_rules: list[str],
    ) -> str:
        title = DRAFT_TITLES.get(draft_type, "Grounded Draft")
        lines: list[str] = [f"# {title}", "", f"**Drafting task:** {task}", ""]

        if learned_rules:
            lines.extend(["## Learned Operator Preferences Applied"])
            for rule in learned_rules[:6]:
                lines.append(f"- {rule}")
            lines.append("")

        lines.extend(["## Executive Summary"])
        first = evidence[0]
        summary_sentence = self._best_sentence(first.text)
        lines.append(f"- The available source material mainly supports the following initial point: {summary_sentence} [{first.citation_id}]")
        if warnings:
            lines.append("- Some source material needs cautious review because extraction warnings were recorded.")
        lines.append("")

        lines.extend(["## Key Facts From Evidence"])
        used = set()
        for ev in evidence[:6]:
            sent = self._best_sentence(ev.text)
            if sent.lower() in used:
                continue
            used.add(sent.lower())
            lines.append(f"- {sent} [{ev.citation_id}]")
        lines.append("")

        lines.extend(["## Issues / Risks / Unclear Points"])
        if warnings:
            for warning in warnings[:8]:
                lines.append(f"- Needs operator review: {warning}")
        else:
            lines.append("- No extraction warnings were recorded, but legal conclusions still require operator review.")
        if any((ev.confidence is not None and ev.confidence < 50) for ev in evidence):
            lines.append("- At least one evidence item came from low-confidence OCR; verify against the original image before relying on it.")
        lines.append("")

        lines.extend(["## Recommended Next Steps"])
        if draft_type == "title_review_summary":
            lines.extend([
                "- Verify party names, property description, consideration, registration details, and chain-of-title documents against originals.",
                "- Check whether encumbrance, mutation, tax, and possession records are available before treating title as clear.",
            ])
        elif draft_type == "notice_summary":
            lines.extend([
                "- Verify the notice date, recipient, demand amount, response deadline, and proof of service.",
                "- Do not send or rely on this summary until an operator confirms unclear OCR portions.",
            ])
        elif draft_type == "document_checklist":
            lines.extend([
                "- Compare extracted documents against the required checklist for the matter type.",
                "- Mark missing originals and unclear scanned pages for manual review.",
            ])
        else:
            lines.extend([
                "- Ask the operator to verify the cited facts against original documents.",
                "- Add any missing documents and regenerate the draft if key evidence is absent.",
            ])
        lines.append("")

        lines.extend(["## Evidence Map"])
        for ev in evidence:
            preview = truncate_middle(ev.text.replace("\n", " "), 260)
            conf = "n/a" if ev.confidence is None else f"{ev.confidence:.1f}"
            lines.append(f"- [{ev.citation_id}] `{ev.filename}`, page {ev.page_number}, method={ev.extraction_method}, confidence={conf}: {preview}")
        lines.append("")
        lines.append("> This is a grounded first-pass internal draft, not legal advice.")
        return "\n".join(lines)

    def _empty_evidence_draft(self, matter_id: str, draft_type: str, warnings: list[str]) -> str:
        title = DRAFT_TITLES.get(draft_type, "Grounded Draft")
        lines = [
            f"# {title}",
            "",
            "## Unable to Generate Grounded Draft",
            "",
            "No retrievable evidence was found for this matter, so the system did not generate factual claims.",
            "",
            "## Warnings",
        ]
        if warnings:
            lines.extend(f"- {w}" for w in warnings)
        else:
            lines.append("- No documents or usable chunks were found.")
        return "\n".join(lines)

    def _best_sentence(self, text: str) -> str:
        sentences = sentence_split(text)
        if not sentences:
            return truncate_middle(" ".join(text.split()), 260)
        # Prefer a sentence with legal-ish signal and not too long.
        signals = ["seller", "purchaser", "notice", "property", "court", "agreement", "amount", "date", "party", "registration"]
        ranked = sorted(
            sentences,
            key=lambda s: (
                sum(1 for token in signals if token in s.lower()),
                -abs(len(s) - 180),
            ),
            reverse=True,
        )
        return truncate_middle(" ".join(ranked[0].split()), 320)

    def _validate_and_repair_citations(self, draft: str, evidence: list[Evidence]) -> tuple[str, list[str]]:
        valid = {f"[{e.citation_id}]" for e in evidence}
        warnings: list[str] = []
        found = set(CITATION_RE.findall(draft))
        invalid = sorted(found - valid)
        if invalid:
            warnings.append(f"Removed invalid citation ids: {invalid}")
            for bad in invalid:
                draft = draft.replace(bad, "[citation removed: invalid]")

        # Add a warning section if factual-looking bullets have no citations.
        unsupported_lines: list[str] = []
        repaired_lines: list[str] = []
        for line in draft.splitlines():
            stripped = line.strip()
            is_bullet = stripped.startswith(("- ", "* "))
            has_citation = bool(CITATION_RE.search(line))
            is_section = stripped.startswith("#") or not stripped
            is_generic = any(
                phrase in stripped.lower()
                for phrase in [
                    "not legal advice",
                    "source material",
                    "some source material",
                    "extraction warnings",
                    "operator review",
                    "not found",
                    "unable to generate",
                    "learned operator",
                    "recommended next steps",
                    "verify",
                    "check whether",
                    "ask the operator",
                ]
            )
            if is_bullet and not has_citation and not is_generic:
                unsupported_lines.append(stripped)
                repaired_lines.append(line + " [Needs source review]")
            else:
                repaired_lines.append(line)

        if unsupported_lines:
            warnings.append(f"{len(unsupported_lines)} bullet(s) lacked citations and were marked for source review.")

        repaired = "\n".join(repaired_lines)
        if not CITATION_RE.search(repaired) and evidence:
            warnings.append("Draft had no valid citations; appended evidence map.")
            repaired += "\n\n## Evidence Map\n" + "\n".join(
                f"- [{e.citation_id}] {e.filename}, page {e.page_number}" for e in evidence
            )

        return repaired, warnings
