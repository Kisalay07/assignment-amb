from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_data_dir: Path = Path("./data")
    app_db_path: Path = Path("./data/app.sqlite3")
    groq_api_key: str | None = None
    groq_model: str = "llama-3.1-8b-instant"
    top_k: int = 8
    chunk_size: int = 900
    chunk_overlap: int = 180
    max_upload_mb: int = 50
    min_ocr_confidence: float = 45.0

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
settings.app_data_dir.mkdir(parents=True, exist_ok=True)
(settings.app_data_dir / "uploads").mkdir(parents=True, exist_ok=True)
(settings.app_data_dir / "processed").mkdir(parents=True, exist_ok=True)
