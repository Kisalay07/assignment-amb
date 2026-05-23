from legal_draft_ai.chunking import chunk_text


def test_chunk_text_preserves_content():
    text = "Sentence one. Sentence two has more content. " * 100
    chunks = chunk_text(text, chunk_size=300, overlap=60)
    assert len(chunks) > 1
    joined = " ".join(chunks)
    assert "Sentence one" in joined
    assert "Sentence two" in joined
