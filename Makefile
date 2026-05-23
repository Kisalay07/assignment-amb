.PHONY: install test api ui sample

install:
	pip install -r requirements.txt

test:
	pytest -q

api:
	uvicorn legal_draft_ai.api:app --reload --host 0.0.0.0 --port 8000

ui:
	streamlit run ui/streamlit_app.py

sample:
	python -m legal_draft_ai.cli ingest sample_data/title_deed_messy.txt --matter-id demo-title
	python -m legal_draft_ai.cli draft demo-title --draft-type title_review_summary
