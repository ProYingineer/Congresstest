"""Open-audit rule files. Every threshold and lexicon used by the pipeline lives here."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

RULES_DIR = Path(__file__).resolve().parent


@lru_cache
def load(name: str) -> dict:
    return yaml.safe_load((RULES_DIR / f"{name}.yaml").read_text(encoding="utf-8"))


def text(name: str) -> str:
    return (RULES_DIR / name).read_text(encoding="utf-8")
