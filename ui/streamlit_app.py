from __future__ import annotations

import sys
from pathlib import Path

# Allows running from repo root without installing package.
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import streamlit as st

from legal_draft_ai.service import LegalDraftService


st.set_page_config(page_title="Ambitio Legal Drafting AI", layout="wide")
st.title("Ambitio Legal Drafting AI")
st.caption("Free local workflow: OCR → retrieval → grounded draft → operator edit learning")

service = LegalDraftService()

with st.sidebar:
    st.header("Matter")
    matter_id = st.text_input("Matter ID", value="demo-title")
    draft_type = st.selectbox(
        "Draft type",
        [
            "title_review_summary",
            "case_fact_summary",
            "notice_summary",
            "document_checklist",
            "internal_memo",
        ],
    )
    top_k = st.slider("Evidence chunks", min_value=3, max_value=15, value=8)

tab_upload, tab_draft, tab_query, tab_learn, tab_status = st.tabs(
    ["1. Upload", "2. Draft", "3. Query Evidence", "4. Learn From Edit", "5. Matter Status"]
)

with tab_upload:
    st.subheader("Upload messy legal-style documents")
    files = st.file_uploader(
        "PDF, image, TXT, DOCX",
        accept_multiple_files=True,
        type=["pdf", "png", "jpg", "jpeg", "tif", "tiff", "txt", "md", "docx"],
    )
    if st.button("Ingest documents", type="primary") and files:
        for file in files:
            result = service.ingest_uploaded_bytes(file.read(), file.name, matter_id)
            st.success(f"Ingested {file.name} as document {result['document_id']}")
            if result["warnings"]:
                st.warning(result["warnings"])
            st.json(result["structured_fields"])

with tab_draft:
    st.subheader("Generate grounded draft")
    task = st.text_area("Task instruction", value="Prepare a cautious first-pass draft using only the source documents.")
    if st.button("Generate draft", type="primary"):
        result = service.draft(matter_id, draft_type, task, top_k)
        st.session_state["last_draft"] = result.draft_markdown
        st.session_state["last_draft_id"] = result.draft_id
        st.session_state["last_draft_type"] = draft_type
        if result.warnings:
            st.warning("\n".join(result.warnings))
        st.markdown(result.draft_markdown)
        with st.expander("Evidence used"):
            for ev in result.evidence:
                st.markdown(f"**[{ev.citation_id}] {ev.filename}, page {ev.page_number}, score={ev.score:.3f}**")
                st.write(ev.text)

with tab_query:
    st.subheader("Inspect source evidence")
    query = st.text_input("Evidence query", value="parties property date amount risk")
    if st.button("Search evidence"):
        results = service.query(matter_id, query, top_k=top_k, draft_type=draft_type)
        for item in results:
            st.markdown(f"**[{item['citation_id']}] {item['filename']} page {item['page_number']} score={item['score']}**")
            st.write(item["text"])

with tab_learn:
    st.subheader("Save operator edit and learn rules")
    original = st.text_area("Original draft", value=st.session_state.get("last_draft", ""), height=220)
    edited = st.text_area("Edited draft", value=st.session_state.get("last_draft", ""), height=260)
    operator_id = st.text_input("Operator ID", value="operator-1")
    if st.button("Save edit and learn", type="primary"):
        result = service.save_edit(
            matter_id=matter_id,
            draft_id=st.session_state.get("last_draft_id"),
            operator_id=operator_id,
            original_draft=original,
            edited_draft=edited,
            draft_type=st.session_state.get("last_draft_type", draft_type),
        )
        st.success(f"Saved edit {result['edit_id']}")
        st.write("Rules learned:")
        for rule in result["rules_learned"]:
            st.markdown(f"- {rule}")
        with st.expander("Diff summary"):
            st.json(result["diff_summary"])

with tab_status:
    st.subheader("Matter status")
    if st.button("Refresh status"):
        st.json(service.matter_status(matter_id))


# ── Injected improvements ─────────────────────────────────────────────────────

with tab_learn:
    st.divider()
    st.subheader("📚 Active Learned Rules")
    st.caption("Rules are sorted by confidence × frequency. Higher = applied first in future drafts.")
    try:
        typed_rules = service.db.get_active_rules_typed(draft_type=draft_type, limit=20)
        if typed_rules:
            ptype_colors = {
                "tone": "🔵", "structure": "🟢", "content_addition": "🟡",
                "content_removal": "🔴", "specificity": "🟣", "format": "⚪", "other": "⚫",
            }
            for r in typed_rules:
                badge = ptype_colors.get(r.get("pattern_type", "other"), "⚫")
                with st.expander(f"{badge} [{r.get('pattern_type','other')}] {r['rule_text'][:80]}"):
                    col1, col2 = st.columns(2)
                    col1.metric("Confidence", f"{r['confidence']:.0%}")
                    col2.metric("Times seen", r["support_count"])
                    if st.button("🗑 Deactivate", key=f"deact_{r['id']}"):
                        service.db.deactivate_rule(r["id"])
                        st.rerun()
        else:
            st.info("No learned rules yet. Submit an operator edit above to start learning.")
    except Exception as e:
        st.warning(f"Could not load rules: {e}")

with tab_status:
    st.divider()
    st.subheader("📊 Grounding Evaluation")
    last_draft = st.session_state.get("last_draft", "")
    if last_draft:
        from legal_draft_ai.evaluation import evaluate_draft, find_uncited_sentences
        eval_result = evaluate_draft(last_draft, pattern_count=len(service.db.get_active_rules(draft_type=draft_type)))
        col1, col2, col3 = st.columns(3)
        col1.metric("Grounding score", f"{eval_result['grounding_score']:.1%}")
        col2.metric("Citation density", f"{eval_result['citation_density']:.2f}/100w")
        col3.metric("Active patterns", eval_result["active_pattern_count"])

        if eval_result["notes"]:
            for note in eval_result["notes"]:
                st.info(note)

        uncited = eval_result.get("uncited_lines", [])
        if uncited:
            st.subheader("⚠️ Uncited lines (hallucination risk)")
            for line in uncited:
                st.warning(line)
    else:
        st.info("Generate a draft first to see grounding metrics.")
