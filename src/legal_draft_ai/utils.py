from __future__ import annotations

import hashlib
import mimetypes
import re
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def guess_mime(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?m)^\s+", "", text)
    return text.strip()


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def safe_filename(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip())
    return name[:180] or "uploaded_file"


def truncate_middle(text: str, max_chars: int = 1600) -> str:
    if len(text) <= max_chars:
        return text
    keep = max_chars // 2
    return text[:keep] + "\n...\n" + text[-keep:]


def sentence_split(text: str) -> list[str]:
    # Lightweight legal-ish sentence splitter.
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n(?=\d+\.|\([a-z]\)|[A-Z][A-Za-z ]{2,}:)", text)
    return [p.strip() for p in parts if p.strip()]
