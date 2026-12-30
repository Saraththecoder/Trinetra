"""Data models for the Trinetra verdict engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

VALID_LABELS = frozenset(
    {"documented", "local_tradition", "conflicts_with_record", "unverified"}
)
RECORD_LABELS = frozenset(
    {"documented", "local_tradition", "conflicts_with_record"}
)


@dataclass(frozen=True)
class RecordInput:
    id: str
    site_id: str
    language: str
    record_ref: str
    version: int
    label: str
    claim_text: str
    aliases: tuple[str, ...]
    source_name: str
    source_url: Optional[str]
    archive_ref: Optional[str]
    excerpt: str
    licence: str
    reviewer: Optional[str]
    last_reviewed: Optional[str]
    sha256: str
    status: str = "reviewed"
    is_fixture: bool = False
    domain: str = "archives_history"
    source_status: str = "approved"


@dataclass(frozen=True)
class EntailmentResult:
    label: str
    supported_quote: str
    rationale: str = ""


EntailmentFn = Callable[[str, RecordInput], Optional[EntailmentResult]]


@dataclass(frozen=True)
class ClaimVerdict:
    sentence_index: int
    claim_index: int
    sentence_text: str
    claim_text: str
    claim_normalized: str
    label: str
    match_method: str  # exact | alias | llm_entailment | mismatch | none
    verdict_status: str  # deterministic | suggested | approved | rejected
    record_id: Optional[str] = None
    citation: Optional[dict[str, Any]] = None
    near_matches: list[dict[str, Any]] = field(default_factory=list)
    mismatches: list[dict[str, Any]] = field(default_factory=list)
    quoted_evidence: Optional[str] = None
    rewrite_template: str = ""
    rewrite_text: str = ""


@dataclass(frozen=True)
class SentenceVerdict:
    sentence_index: int
    sentence_text: str
    summary_label: str  # one of VALID_LABELS or "mixed" (never rounds up)
    claims: list[ClaimVerdict]


@dataclass(frozen=True)
class ScriptCheckResult:
    site_id: str
    language: str
    sentences: list[SentenceVerdict]
    has_fixture_evidence: bool
    live_llm_enabled: bool
