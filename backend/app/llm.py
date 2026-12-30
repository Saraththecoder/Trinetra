"""Optional env-configured LLM entailment adapter using httpx (no provider SDKs)."""
from __future__ import annotations

import json
import logging
from typing import Optional

import httpx

from .config import Settings
from .engine.models import EntailmentResult, RecordInput
from .engine.verdict import build_entailment_messages

logger = logging.getLogger(__name__)


def make_entailment_fn(settings: Settings):
    """Return an entailment callable when LIVE_LLM_ENABLED and configured, else None."""
    if not settings.llm_configured:
        return None

    def _check(claim_text: str, record: RecordInput) -> Optional[EntailmentResult]:
        messages = build_entailment_messages(claim_text, record)
        url = f"{settings.llm_base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": settings.llm_model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        try:
            with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
            content = body["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            label = str(parsed.get("label") or "").strip()
            quote = str(parsed.get("supported_quote") or "").strip()
            rationale = str(parsed.get("rationale") or "").strip()
            if not label or not quote:
                return None
            return EntailmentResult(
                label=label,
                supported_quote=quote,
                rationale=rationale,
            )
        except Exception as exc:
            logger.warning("LLM entailment call failed (falling back to unverified): %s", exc)
            return None

    return _check
