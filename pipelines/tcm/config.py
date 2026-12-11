"""Runtime configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _env(
        "DATABASE_URL", "postgresql://tcm:tcm@localhost:5432/tcm"))

    # LYAPI (https://ly.govapi.tw/v2). A token from data.openfun.tw lifts rate limits.
    lyapi_base: str = field(default_factory=lambda: _env("LYAPI_BASE", "https://ly.govapi.tw/v2"))
    lyapi_token: str | None = field(default_factory=lambda: _env("LYAPI_TOKEN"))
    lyapi_min_interval: float = field(default_factory=lambda: float(_env("LYAPI_MIN_INTERVAL", "0.5")))

    # Raw evidence store. Local dir always; S3/R2 if RAW_S3_BUCKET is set.
    raw_dir: Path = field(default_factory=lambda: Path(_env("RAW_DIR", str(REPO_ROOT / "data" / "raw"))))
    raw_s3_bucket: str | None = field(default_factory=lambda: _env("RAW_S3_BUCKET"))
    raw_s3_endpoint: str | None = field(default_factory=lambda: _env("RAW_S3_ENDPOINT"))  # R2: https://<acct>.r2.cloudflarestorage.com

    # Political context: which caucuses form the governing camp for each term.
    # Term 11 (2024–2028): the Executive Yuan is formed by 民主進步黨.
    ruling_caucuses: dict[int, set[str]] = field(default_factory=lambda: {
        11: set(filter(None, (_env("RULING_CAUCUSES_11", "民主進步黨") or "").split(","))),
    })

    # Track B classifier: any OpenAI-compatible endpoint (Ollama, vLLM, llama.cpp server)
    llm_base_url: str | None = field(default_factory=lambda: _env("LLM_BASE_URL"))   # e.g. http://localhost:11434/v1
    llm_model: str | None = field(default_factory=lambda: _env("LLM_MODEL"))         # e.g. qwen2.5:14b-instruct
    llm_api_key: str = field(default_factory=lambda: _env("LLM_API_KEY", "not-needed"))

    # Embeddings (optional): sentence-transformers model with 1024-d output
    embed_model: str | None = field(default_factory=lambda: _env("EMBED_MODEL"))     # e.g. BAAI/bge-m3

    export_dir: Path = field(default_factory=lambda: Path(_env("EXPORT_DIR", str(REPO_ROOT / "web" / "public" / "data"))))

    def is_ruling(self, term: int, caucus: str | None) -> bool:
        return bool(caucus) and caucus in self.ruling_caucuses.get(term, set())


settings = Settings()
