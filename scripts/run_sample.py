from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from legal_draft_ai.service import LegalDraftService


def main():
    service = LegalDraftService()
    matter_id = "demo-title"
    sample = ROOT / "sample_data" / "title_deed_messy.txt"
    print("Ingesting:", sample)
    print(service.ingest_file(sample, matter_id))
    print("\nGenerating draft...\n")
    result = service.draft(matter_id, "title_review_summary")
    print(result.draft_markdown)


if __name__ == "__main__":
    main()
