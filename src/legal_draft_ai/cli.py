from __future__ import annotations

import argparse
from pathlib import Path

from .service import LegalDraftService


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambitio Legal Drafting AI CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest_p = sub.add_parser("ingest", help="Ingest a document")
    ingest_p.add_argument("file", type=Path)
    ingest_p.add_argument("--matter-id", required=True)

    draft_p = sub.add_parser("draft", help="Generate a grounded draft")
    draft_p.add_argument("matter_id")
    draft_p.add_argument("--draft-type", default="internal_memo",
                         choices=["title_review_summary", "case_fact_summary", "notice_summary", "document_checklist", "internal_memo"])
    draft_p.add_argument("--task", default=None)
    draft_p.add_argument("--top-k", type=int, default=8)

    query_p = sub.add_parser("query", help="Retrieve evidence")
    query_p.add_argument("matter_id")
    query_p.add_argument("query")
    query_p.add_argument("--top-k", type=int, default=5)

    edit_p = sub.add_parser("learn-edit", help="Learn from an edited draft")
    edit_p.add_argument("matter_id")
    edit_p.add_argument("--original-file", type=Path, required=True)
    edit_p.add_argument("--edited-file", type=Path, required=True)
    edit_p.add_argument("--draft-id", type=int, default=None)
    edit_p.add_argument("--draft-type", default=None)

    args = parser.parse_args()
    service = LegalDraftService()

    if args.command == "ingest":
        result = service.ingest_file(args.file, args.matter_id)
        print(result)
    elif args.command == "draft":
        result = service.draft(args.matter_id, args.draft_type, args.task, args.top_k)
        print(result.draft_markdown)
        print("\n---")
        print(f"draft_id={result.draft_id}")
    elif args.command == "query":
        results = service.query(args.matter_id, args.query, args.top_k)
        for item in results:
            print(f"[{item['citation_id']}] score={item['score']} {item['filename']} p.{item['page_number']}")
            print(item["text"])
            print()
    elif args.command == "learn-edit":
        original = args.original_file.read_text(encoding="utf-8")
        edited = args.edited_file.read_text(encoding="utf-8")
        result = service.save_edit(args.matter_id, original, edited, args.draft_id, draft_type=args.draft_type)
        print(result)


if __name__ == "__main__":
    main()
