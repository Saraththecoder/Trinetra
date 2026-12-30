"""Fixed-template rewrites (Rule 8). No new facts, never calls tradition 'fake'."""
from __future__ import annotations

from typing import Optional

_LOWERCASE_STARTERS = frozenset(
    {"a", "an", "the", "it", "this", "these", "that", "those", "local", "some", "many"}
)


def _format_clause(claim_text: str) -> str:
    text = (claim_text or "").strip().rstrip(".")
    if not text:
        return ""
    first_word = text.split()[0]
    if first_word.casefold() in _LOWERCASE_STARTERS and first_word[0].isupper():
        text = text[0].lower() + text[1:]
    return text


def build_rewrite_template(label: str) -> str:
    if label == "documented":
        return "{claim_text}"
    if label == "local_tradition":
        return "Local tradition holds that {claim_clause}."
    if label == "conflicts_with_record":
        return (
            "Note: this statement conflicts with {source_name} ({record_ref}). "
            "Please verify against the record before presenting it."
        )
    return "[Unverified — confirm against a reviewed record or omit before presenting:] {claim_text}"


def build_rewrite(
    label: str,
    claim_text: str,
    source_name: Optional[str],
    record_ref: Optional[str],
) -> str:
    claim = (claim_text or "").strip()
    if label == "documented":
        return claim
    if label == "local_tradition":
        return f"Local tradition holds that {_format_clause(claim)}."
    if label == "conflicts_with_record":
        src = (source_name or "a reviewed record").strip()
        ref = (record_ref or "ref pending").strip()
        return (
            f"Note: this statement conflicts with {src} ({ref}). "
            "Please verify against the record before presenting it."
        )
    return f"[Unverified — confirm against a reviewed record or omit before presenting:] {claim}"
