"""Track B — masked-text classification with an open-weight model served by
any OpenAI-compatible endpoint (Ollama, vLLM, llama.cpp, LM Studio …).

The prompt is published in rules/classifier_prompt.md. Only masked text is
ever sent. If no endpoint is configured, track B is skipped and the final
label is track A's.

Combination rule (published in METHODOLOGY):
  final = model label when available and valid, else rule label;
  BUT a rule-PROCEDURAL paragraph (too short / mostly procedure) stays
  PROCEDURAL, so the model cannot inflate the substance denominator.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from .. import rules
from ..config import settings
from .features import PROCEDURAL

log = logging.getLogger(__name__)
LABELS = {"SUBSTANTIVE", "RHETORIC", "PROCEDURAL"}
CLASSIFIER_VERSION_RULES = "rules-v1"


class ModelClassifier:
    def __init__(self, base_url: str, model: str, api_key: str = "not-needed"):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.http = httpx.Client(timeout=120.0, headers={"Authorization": f"Bearer {api_key}"})
        self.system = rules.text("classifier_prompt.md")
        self.version = f"llm:{model}"

    def classify(self, masked_text: str) -> str | None:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": self.system},
                {"role": "user", "content": masked_text},
            ],
        }
        try:
            r = self.http.post(self.url, json=body)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        except Exception as e:  # network / server errors → fall back to rules
            log.warning("model classification failed: %s", e)
            return None
        m = re.search(r"\{.*?\}", content, re.S)
        try:
            label = json.loads(m.group(0))["label"] if m else content.strip()
        except (ValueError, KeyError):
            label = content.strip()
        label = str(label).upper().strip()
        return label if label in LABELS else None


def from_settings() -> ModelClassifier | None:
    if settings.llm_base_url and settings.llm_model:
        return ModelClassifier(settings.llm_base_url, settings.llm_model, settings.llm_api_key)
    return None


def combine(rule_label: str, model_label: str | None) -> str:
    if rule_label == PROCEDURAL:
        return PROCEDURAL
    return model_label or rule_label
