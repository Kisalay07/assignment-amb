from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .database import Database
from .models import Evidence
from .utils import normalize_whitespace


TOKEN_RE = re.compile(r"\b[A-Za-z0-9][A-Za-z0-9/-]{1,}\b")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text)]


DRAFT_QUERY_EXPANSIONS = {
    "title_review_summary": "title ownership sale deed property schedule encumbrance consideration seller purchaser registration mutation risk",
    "case_fact_summary": "facts chronology petitioner respondent court order dispute issue date claim",
    "notice_summary": "notice sender recipient demand deadline reply breach amount action",
    "document_checklist": "missing required document certificate registration receipt proof identity schedule annexure",
    "internal_memo": "issue facts risk recommendation evidence next steps uncertainty",
}

# Sentence-transformers is optional — loaded lazily on first use
_SEMANTIC_MODEL = None
_SEMANTIC_AVAILABLE: bool | None = None  # None = not yet checked


def _get_semantic_model():
    global _SEMANTIC_MODEL, _SEMANTIC_AVAILABLE
    if _SEMANTIC_AVAILABLE is not None:
        return _SEMANTIC_MODEL
    try:
        from sentence_transformers import SentenceTransformer as _ST
        _SEMANTIC_MODEL = _ST("all-MiniLM-L6-v2")
        _SEMANTIC_AVAILABLE = True
    except Exception:
        _SEMANTIC_MODEL = None
        _SEMANTIC_AVAILABLE = False
    return _SEMANTIC_MODEL


class HybridRetriever:
    def __init__(self, db: Database):
        self.db = db

    def retrieve(
        self,
        matter_id: str,
        query: str,
        top_k: int = 8,
        draft_type: str | None = None,
    ) -> list[Evidence]:
        all_chunks = self.db.list_matter_chunks(matter_id)
        if not all_chunks:
            return []

        expanded_query = query
        if draft_type and draft_type in DRAFT_QUERY_EXPANSIONS:
            expanded_query = f"{query} {DRAFT_QUERY_EXPANSIONS[draft_type]}"

        texts = [c.text for c in all_chunks]
        bm25_scores = self._bm25_scores(expanded_query, texts)
        tfidf_scores = self._tfidf_scores(expanded_query, texts)
        semantic_scores = self._semantic_scores(query, texts)  # uses original query (no expansion)

        combined: list[tuple[float, Evidence]] = []
        for idx, chunk in enumerate(all_chunks):
            conf_bonus = 0.03 if chunk.confidence is None else (0.02 if chunk.confidence >= 70 else (-0.05 if chunk.confidence < 40 else 0.0))

            # Weighted fusion: semantic gets 30% when available, otherwise redistribute
            if _SEMANTIC_AVAILABLE:
                score = 0.38 * bm25_scores[idx] + 0.32 * tfidf_scores[idx] + 0.30 * semantic_scores[idx] + conf_bonus
            else:
                score = 0.52 * bm25_scores[idx] + 0.45 * tfidf_scores[idx] + conf_bonus

            evidence = Evidence(
                citation_id=chunk.citation_id,
                document_id=chunk.document_id,
                filename=chunk.filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                score=float(score),
                text=chunk.text,
                extraction_method=chunk.extraction_method,
                confidence=chunk.confidence,
            )
            combined.append((score, evidence))

        combined.sort(key=lambda item: item[0], reverse=True)

        selected: list[Evidence] = []
        seen_norms: set[str] = set()
        for _, ev in combined:
            norm = normalize_whitespace(ev.text.lower())[:350]
            if norm in seen_norms:
                continue
            seen_norms.add(norm)
            selected.append(ev)
            if len(selected) >= top_k:
                break

        return selected

    def _semantic_scores(self, query: str, texts: list[str]) -> list[float]:
        model = _get_semantic_model()
        if not _SEMANTIC_AVAILABLE or not model or not texts:
            return [0.0] * len(texts)
        try:
            import numpy as np
            all_texts = [query] + texts
            embeddings = model.encode(all_texts, normalize_embeddings=True, show_progress_bar=False)
            q_vec = embeddings[0]
            doc_vecs = embeddings[1:]
            sims = (doc_vecs @ q_vec).tolist()
            max_sim = max(sims) if sims else 1.0
            return [s / max(max_sim, 1e-9) for s in sims]
        except Exception:
            return [0.0] * len(texts)

    def _tfidf_scores(self, query: str, texts: list[str]) -> list[float]:
        try:
            vectorizer = TfidfVectorizer(token_pattern=r"(?u)\b[A-Za-z0-9][A-Za-z0-9/-]{1,}\b", ngram_range=(1, 2))
            matrix = vectorizer.fit_transform(texts + [query])
            sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
            return [float(x) for x in sims]
        except Exception:
            return [0.0 for _ in texts]

    def _bm25_scores(self, query: str, texts: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
        tokenized_docs = [tokenize(t) for t in texts]
        query_tokens = tokenize(query)
        if not tokenized_docs or not query_tokens:
            return [0.0 for _ in texts]

        doc_freq: dict[str, int] = defaultdict(int)
        doc_lens = [len(doc) for doc in tokenized_docs]
        avg_len = sum(doc_lens) / max(1, len(doc_lens))

        for doc in tokenized_docs:
            for term in set(doc):
                doc_freq[term] += 1

        n_docs = len(tokenized_docs)
        raw_scores: list[float] = []
        for doc, doc_len in zip(tokenized_docs, doc_lens):
            tf = Counter(doc)
            score = 0.0
            for term in query_tokens:
                if term not in tf:
                    continue
                idf = math.log(1 + (n_docs - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
                numerator = tf[term] * (k1 + 1)
                denominator = tf[term] + k1 * (1 - b + b * doc_len / max(1, avg_len))
                score += idf * numerator / max(denominator, 1e-9)
            raw_scores.append(score)

        max_score = max(raw_scores) if raw_scores else 0
        if max_score <= 0:
            return [0.0 for _ in texts]
        return [s / max_score for s in raw_scores]
