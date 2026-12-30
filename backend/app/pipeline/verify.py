"""Simplified visitor-first heritage claim verification pipeline.

Flow:
  Input -> split into claims -> check saved real passages first (if any) ->
  otherwise search approved 7 domains -> pick best 5 English passages ->
  ONE Gemini call returning label, passage_index, and verbatim quote ->
  4 code checks only:
    a. quote exists verbatim in that passage
    b. years and numbers match for Has proof
    c. god/miracle claims (and oral-tradition phrasing) are never Has proof
    d. source is approved (sacred-texts.com is People's story only)
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..domain_router import classify_domain
from ..engine.models import RECORD_LABELS
from ..engine.normalize import extract_facts, normalize_text, quote_exists_in_excerpt
from ..engine.rewrite import build_rewrite
from ..engine.split import split_claims, split_sentences
from .adapters import (
    ERROR_DISPLAY_LABEL,
    ERROR_REASONS,
    FOLKLORE_HOSTS,
    LLMAdapter,
    REVIEW_NOTICE,
    SIMPLE_LABELS,
    SearchAdapter,
    SearchResult,
    TTLCache,
    clean_conversational_query,
    is_english_text,
    match_approved_source,
)

# Passage-level oral tradition markers: even in an archive/gazetteer,
# these mean the passage records a legend/belief rather than documented fact.
_ORAL_TRADITION_RE = re.compile(
    r"\b("
    r"it\s+is\s+said\s+that|said\s+to\s+have|said\s+that|"
    r"legend\s+(?:says|holds|recounts|states|tells|has\s+it)|"
    r"according\s+to\s+(?:local\s+)?(?:legend|tradition|folklore|myth|storytellers)|"
    r"local\s+(?:tradition|legend|lore|story|belief)|"
    r"oral\s+(?:account|tradition|history)|"
    r"folklore|mythology|mythical|folktale|folk\s+tale|"
    r"believed\s+(?:that|to\s+be|by\s+many)|tradition\s+holds|"
    r"storytellers?\s+(?:say|recount|tell)|"
    r"supposedly|popularly\s+believed|"
    r"spiritual\s+(?:idea|belief|tradition|significance)|"
    r"religious\s+(?:belief|tradition|story)|sacred\s+(?:story|myth|legend)"
    r")\b",
    flags=re.IGNORECASE,
)

# Claim-level god/miracle/supernatural guard: NEVER Has proof (Documented).
_BELIEF_OR_SUPERNATURAL_RE = re.compile(
    r"\b("
    r"god|gods|goddess|goddesses|deity|deities|lord\s+shiva|shiva|vishnu|brahma|"
    r"murugan|parvati|ganesha|krishna|rama|devi|durga|kali|hanuman|brahman|"
    r"avatar|incarnation|divine|miracle|miraculous|miraculously|supernatural|"
    r"curse|cursed|boon|blessed\s+the|blessing|apparition|celestial|heavenly|"
    r"column\s+of\s+fire|pillar\s+of\s+fire|descends\s+upon|descended\s+from|"
    r"walked\s+across\s+the\s+water|magical|magic|demon|demons|asura|angel|"
    r"spirit|spirits|ghost|haunted|prophecy|prophesied|immortal|sacred\s+vision|"
    r"in\s+a\s+dream|showed\s+him\s+in\s+a\s+dream|healing\s+waters"
    r")\b",
    flags=re.IGNORECASE,
)

_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_SCORE_STOPWORDS = frozenset(
    {"the", "a", "an", "in", "on", "at", "of", "by", "to", "and", "or", "was", "were", "is", "are", "for", "from", "with"}
)
_SPELLING_ALIASES: dict[str, tuple[str, ...]] = {
    "thanjavur": ("tanjore", "tanjavur"),
    "tanjavur": ("thanjavur", "tanjore"),
    "tanjore": ("thanjavur", "tanjavur"),
    "tiruvannamalai": ("thiruvannamalai", "arunachala"),
    "arunachala": ("tiruvannamalai", "thiruvannamalai"),
    "annamalaiyar": ("arunachaleswarar", "arunachalesvara"),
    "rajaraja": ("raja raja",),
    "krishnadevaraya": ("krishna deva raya",),
}


def is_oral_tradition_passage(excerpt: str) -> bool:
    return bool(_ORAL_TRADITION_RE.search(excerpt or ""))


def is_belief_or_supernatural_claim(claim_text: str) -> bool:
    return bool(_BELIEF_OR_SUPERNATURAL_RE.search(claim_text or ""))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_source_prose(text: str) -> str:
    cleaned = _MD_IMAGE_RE.sub(" ", text or "")
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


_COMPLETION_YEAR_RE = re.compile(
    r"\b(?:completed|finished)\b[^.;]{0,40}?\b(1\d{3}|20\d{2})\b",
    flags=re.IGNORECASE,
)
_YEAR_RANGE_RE = re.compile(
    r"\b(?:between\s+)?(1\d{3}|20\d{2})\s*(?:and|to|[-–—])\s*(1\d{3}|20\d{2})\b",
    flags=re.IGNORECASE,
)


def _check_dates_and_numbers(claim_text: str, excerpt: str) -> list[dict[str, object]]:
    """Code check (b): years and numbers only — never word-for-word proper names.

    Also: if the claim says 'completed'/'finished' in a year and the excerpt gives a
    date range (e.g. 'between 1003 and 1010'), the year must match the END of the range.
    """
    cf = extract_facts(claim_text)
    rf = extract_facts(excerpt)
    mismatches: list[dict[str, object]] = []
    for d in sorted(cf.dates - rf.dates):
        mismatches.append({"kind": "date", "claim_value": d, "record_values": sorted(rf.dates)})
    for n in sorted(cf.numbers - rf.numbers):
        mismatches.append({"kind": "number", "claim_value": n, "record_values": sorted(rf.numbers)})
    ranges = _YEAR_RANGE_RE.findall(excerpt or "")
    if ranges:
        for cy in _COMPLETION_YEAR_RE.findall(claim_text or ""):
            cy_i = int(cy)
            for start, end in ranges:
                if int(start) <= cy_i < int(end):
                    mismatches.append(
                        {
                            "kind": "date",
                            "claim_value": f"completed {cy}",
                            "record_values": [f"{start}-{end} (end {end})"],
                        }
                    )
                    break
    return mismatches


def _passage_score(claim_text: str, passage: str) -> float:
    c_tokens = set(normalize_text(claim_text).split()) - _SCORE_STOPWORDS
    if not c_tokens:
        return 0.0
    p_norm = normalize_text(passage)
    p_tokens = set(p_norm.split())
    hits = 0
    for tok in c_tokens:
        if tok in p_tokens or any(alias in p_norm for alias in _SPELLING_ALIASES.get(tok, ())):
            hits += 1
    claim_nums = set(re.findall(r"\b\d{3,4}\b", claim_text or ""))
    num_hits = sum(1 for n in claim_nums if n in p_tokens)
    return (hits / len(c_tokens)) + (0.5 * num_hits)


def _select_top_english_passages(
    claim_text: str,
    sources: list[SearchResult],
    *,
    limit: int = 5,
    min_score: float = 0.0,
) -> list[tuple[SearchResult, str]]:
    """Pick the best `limit` English prose passages across approved sources."""
    claim_is_english = is_english_text(claim_text)
    scored: list[tuple[float, int, SearchResult, str]] = []
    seen: set[tuple[str, str]] = set()
    for src in sources:
        cleaned = _clean_source_prose(src.text)
        if not cleaned:
            continue
        sents = split_sentences(cleaned)
        if len(sents) <= 2:
            windows = [cleaned[:900]]
        else:
            windows = []
            for i in range(len(sents)):
                w = sents[i]
                if len(w) < 280 and i + 1 < len(sents):
                    w = f"{w} {sents[i + 1]}"
                windows.append(w[:900])
        # Keep top 2 windows per source so one page doesn't drown out all 5 slots.
        local: list[tuple[float, str]] = []
        for w in windows:
            if claim_is_english and not is_english_text(w):
                continue
            sc = _passage_score(claim_text, w)
            if sc > min_score:
                local.append((sc, w))
        local.sort(key=lambda item: item[0], reverse=True)
        for sc, w in local[:2]:
            key = (src.source_url, w[:120])
            if key in seen:
                continue
            seen.add(key)
            scored.append((sc, 0 if src.is_saved_source else 1, src, w))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(src, w) for _, _, src, w in scored[:limit]]


def _filter_approved(raw_results: list[SearchResult]) -> list[SearchResult]:
    out: list[SearchResult] = []
    for r in raw_results:
        matched = match_approved_source(r.source_url)
        if matched is None or not r.is_identifiable_source:
            continue
        out.append(
            SearchResult(
                source_name=r.source_name or matched["source_name"],
                source_url=r.source_url,
                item_ref=r.item_ref,
                title=r.title,
                text=r.text,
                domain=matched["domain"],
                # Code check (d): sacred-texts.com is People's story only; IGNCA judged by passage.
                is_folklore=matched["host"] in FOLKLORE_HOSTS,
                publisher=r.publisher,
                mediatype=r.mediatype,
                is_identifiable_source=r.is_identifiable_source,
                is_saved_source=r.is_saved_source,
                saved_at=r.saved_at,
            )
        )
    return out


@dataclass(frozen=True)
class VerifiedClaim:
    sentence_index: int
    claim_index: int
    claim_text: str
    label: str  # internal code: documented | local_tradition | conflicts_with_record | unverified
    display_label: str  # simple UI label: Has proof | People's story | Records say different | We don't know
    reason: str  # ok | out_of_scope | no_evidence | search_failure | quota_error | quote_not_found | mismatch | llm_failure
    detected_domain: str
    out_of_scope: bool
    citation: Optional[dict[str, Any]] = None
    mismatches: list[dict[str, Any]] = field(default_factory=list)
    rewrite_text: str = ""
    review_notice: str = REVIEW_NOTICE
    from_cache: bool = False
    saved_result_at: Optional[str] = None
    translated_query: Optional[str] = None
    translated_summary: Optional[str] = None


def _load_saved_result(path: Optional[Path], cache_key: str) -> Optional[dict[str, Any]]:
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        item = (data.get("items") or {}).get(cache_key)
        return item if isinstance(item, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _simple_rewrite(label: str, claim_text: str, source_name: Optional[str], item_ref: Optional[str]) -> str:
    if label == "unverified":
        return f"[We don't know — verify before presenting:] {claim_text.strip()}"
    return build_rewrite(label, claim_text, source_name, item_ref)


def _unverified(
    s_idx: int,
    c_idx: int,
    claim_text: str,
    domain: str,
    reason: str,
    *,
    out_of_scope: bool = False,
    mismatches: Optional[list[dict[str, Any]]] = None,
) -> VerifiedClaim:
    return VerifiedClaim(
        sentence_index=s_idx,
        claim_index=c_idx,
        claim_text=claim_text,
        label="unverified",
        display_label=ERROR_DISPLAY_LABEL if reason in ERROR_REASONS else SIMPLE_LABELS["unverified"],
        reason=reason,
        detected_domain=domain,
        out_of_scope=out_of_scope,
        mismatches=mismatches or [],
        rewrite_text=_simple_rewrite("unverified", claim_text, None, None),
        review_notice=REVIEW_NOTICE,
    )


def _make_verdict(
    s_idx: int,
    c_idx: int,
    claim_text: str,
    label: str,
    src: SearchResult,
    quoted: str,
    mismatches: list[dict[str, Any]],
    *,
    is_secondary_reference: bool = False,
) -> VerifiedClaim:
    now = datetime.now(timezone.utc).isoformat()
    display = (
        f"From {src.source_name}"
        if label == "secondary_reference"
        else SIMPLE_LABELS.get(label, SIMPLE_LABELS["unverified"])
    )
    return VerifiedClaim(
        sentence_index=s_idx,
        claim_index=c_idx,
        claim_text=claim_text,
        label=label,
        display_label=display,
        reason="secondary_reference" if is_secondary_reference else "ok",
        detected_domain=src.domain,
        out_of_scope=False,
        citation={
            "domain": src.domain,
            "source_name": src.source_name,
            "source_url": src.source_url,
            "item_ref": src.item_ref,
            "excerpt": quoted,
            "checked_at": now,
            "sha256": _sha256(quoted),
            "is_saved_source": src.is_saved_source,
            "saved_at": src.saved_at,
            "is_secondary_reference": is_secondary_reference,
        },
        mismatches=mismatches if label == "conflicts_with_record" else [],
        rewrite_text=_simple_rewrite(
            "unverified" if label == "secondary_reference" else label,
            claim_text,
            src.source_name,
            src.item_ref,
        ),
        review_notice=REVIEW_NOTICE,
    )


def _evaluate_candidates(
    s_idx: int,
    c_idx: int,
    claim_text: str,
    domain: str,
    candidates: list[tuple[SearchResult, str]],
    llm_adapter: Optional[LLMAdapter],
    *,
    secondary_mode: bool = False,
) -> VerifiedClaim:
    claim_is_belief = is_belief_or_supernatural_claim(claim_text)

    if not candidates:
        return _unverified(s_idx, c_idx, claim_text, domain, "no_evidence")

    # No-LLM mode: exact normalized substring check only.
    if llm_adapter is None:
        for src, _ in candidates:
            if not quote_exists_in_excerpt(claim_text, src.text):
                continue
            quoted = claim_text.strip()
            if claim_is_belief or is_oral_tradition_passage(quoted) or src.is_folklore:
                label = "local_tradition"
            elif secondary_mode:
                label = "secondary_reference"
            else:
                label = "documented"
            return _make_verdict(
                s_idx, c_idx, claim_text, label, src, quoted, [],
                is_secondary_reference=secondary_mode,
            )
        return _unverified(s_idx, c_idx, claim_text, domain, "no_evidence")

    # ONE Gemini call for up to 5 English passages.
    if hasattr(llm_adapter, "judge_batch"):
        judgment, llm_err = llm_adapter.judge_batch(
            claim_text, [(src.source_name, p) for src, p in candidates]
        )
    else:
        # Backwards compatibility for minimal fake test adapters implementing only judge().
        src0, p0 = candidates[0]
        judgment, llm_err = llm_adapter.judge(claim_text, p0, src0.source_name)

    if llm_err:
        return _unverified(s_idx, c_idx, claim_text, domain, llm_err)
    if judgment is None or judgment.label not in RECORD_LABELS:
        return _unverified(s_idx, c_idx, claim_text, domain, "no_evidence")

    p_idx = getattr(judgment, "passage_index", 0) or 1
    if p_idx < 1 or p_idx > len(candidates):
        p_idx = 1
    src, chosen_passage = candidates[p_idx - 1]
    quoted = judgment.quoted_excerpt

    # Code check (a): quote really exists verbatim in that exact passage.
    if not quote_exists_in_excerpt(quoted, chosen_passage):
        return _unverified(s_idx, c_idx, claim_text, domain, "quote_not_found")

    label = judgment.label

    # Code check (d): sacred-texts.com is People's story ONLY (never Has proof or Records say different).
    if src.is_folklore and label in {"documented", "conflicts_with_record"}:
        label = "local_tradition"
    # Code check (c): god/miracle/supernatural claims & oral-tradition passages are NEVER Has proof.
    elif label == "documented" and (claim_is_belief or is_oral_tradition_passage(quoted)):
        label = "local_tradition"
    # Tier 2 safeguard: Wikipedia/Wikidata can NEVER produce green 'Has proof'.
    elif secondary_mode and label == "documented":
        label = "secondary_reference"

    # Code check (b): years and numbers must match for factual verdicts (no word-for-word name check).
    mismatches = _check_dates_and_numbers(claim_text, quoted)
    if label in {"documented", "secondary_reference"} and mismatches:
        return _unverified(s_idx, c_idx, claim_text, domain, "mismatch", mismatches=mismatches)

    return _make_verdict(
        s_idx, c_idx, claim_text, label, src, quoted, mismatches,
        is_secondary_reference=secondary_mode,
    )


def verify_single_claim(
    s_idx: int,
    c_idx: int,
    claim_text: str,
    *,
    search_adapter: SearchAdapter,
    saved_search_adapter: Optional[SearchAdapter] = None,
    saved_results_path: Optional[Path] = None,
    secondary_search_adapter: Optional[SearchAdapter] = None,
    llm_adapter: Optional[LLMAdapter] = None,
    cache: Optional[TTLCache] = None,
) -> VerifiedClaim:
    route = classify_domain(claim_text)
    if route.out_of_scope:
        return _unverified(s_idx, c_idx, claim_text, route.domain, "out_of_scope", out_of_scope=True)

    cache_key = _sha256(normalize_text(claim_text))
    saved_item = _load_saved_result(saved_results_path, cache_key)
    if saved_item is not None:
        return VerifiedClaim(
            sentence_index=s_idx,
            claim_index=c_idx,
            claim_text=claim_text,
            label=str(saved_item["label"]),
            display_label=str(saved_item["display_label"]),
            reason=str(saved_item.get("reason") or "ok"),
            detected_domain=str(saved_item.get("detected_domain") or route.domain),
            out_of_scope=bool(saved_item.get("out_of_scope", False)),
            citation=saved_item.get("citation"),
            mismatches=list(saved_item.get("mismatches") or []),
            rewrite_text=str(saved_item.get("rewrite_text") or ""),
            review_notice=REVIEW_NOTICE,
            from_cache=True,
            saved_result_at=str(saved_item.get("saved_at") or "") or None,
        )

    if cache is not None:
        cached = cache.get(cache_key)
        if isinstance(cached, VerifiedClaim):
            return VerifiedClaim(
                sentence_index=s_idx,
                claim_index=c_idx,
                claim_text=claim_text,
                label=cached.label,
                display_label=cached.display_label,
                reason=cached.reason,
                detected_domain=cached.detected_domain,
                out_of_scope=cached.out_of_scope,
                citation=cached.citation,
                mismatches=cached.mismatches,
                rewrite_text=cached.rewrite_text,
                review_notice=REVIEW_NOTICE,
                from_cache=True,
                saved_result_at=cached.saved_result_at,
            )

    search_q = clean_conversational_query(claim_text)

    # Check saved real passages FIRST (skips slow live search when a saved passage matches).
    if saved_search_adapter is not None:
        saved_raw, saved_err = saved_search_adapter.search(search_q)
        if not saved_err and saved_raw:
            saved_sources = _filter_approved(saved_raw)
            saved_cands = _select_top_english_passages(
                search_q, saved_sources, limit=5, min_score=0.35
            )
            if saved_cands:
                saved_verdict = _evaluate_candidates(
                    s_idx, c_idx, claim_text, route.domain, saved_cands, llm_adapter
                )
                if saved_verdict.label != "unverified" or saved_verdict.reason in ERROR_REASONS:
                    if cache is not None and saved_verdict.label != "unverified":
                        cache.set(cache_key, saved_verdict)
                    return saved_verdict

    # Fallback to live search across the 7 approved domains.
    raw_results, search_err = search_adapter.search(search_q)
    if search_err:
        return _unverified(s_idx, c_idx, claim_text, route.domain, search_err)

    approved = _filter_approved(raw_results)
    candidates = _select_top_english_passages(search_q, approved, limit=5)
    verdict = _evaluate_candidates(s_idx, c_idx, claim_text, route.domain, candidates, llm_adapter)

    # Tier 2 fallback: check Wikipedia/Wikidata ONLY when Tier 1 returned no_evidence.
    if (
        verdict.label == "unverified"
        and verdict.reason == "no_evidence"
        and secondary_search_adapter is not None
    ):
        sec_raw, sec_err = secondary_search_adapter.search(search_q)
        if not sec_err and sec_raw:
            sec_cands = _select_top_english_passages(search_q, sec_raw, limit=5)
            if sec_cands:
                sec_verdict = _evaluate_candidates(
                    s_idx, c_idx, claim_text, route.domain, sec_cands, llm_adapter, secondary_mode=True
                )
                if sec_verdict.label != "unverified" or sec_verdict.reason in ERROR_REASONS:
                    verdict = sec_verdict

    if cache is not None and verdict.label != "unverified":
        cache.set(cache_key, verdict)
    return verdict


def verify_input(
    text: str,
    *,
    search_adapter: SearchAdapter,
    saved_search_adapter: Optional[SearchAdapter] = None,
    saved_results_path: Optional[Path] = None,
    secondary_search_adapter: Optional[SearchAdapter] = None,
    llm_adapter: Optional[LLMAdapter] = None,
    cache: Optional[TTLCache] = None,
    language: str = "en",
) -> dict[str, Any]:
    """Run the simplified visitor/guide pipeline on one or more sentences.

    Supports English directly (0 extra calls) and Tamil/Hindi/Telugu/Kannada by
    translating the query to English for source checking while preserving the
    untouched original English excerpt & SHA-256.
    """
    target_lang = language if language in {"en", "ta", "hi", "te", "kn"} else "en"
    original_text = (text or "").strip()
    check_text = original_text
    translated_input_en: Optional[str] = None

    # Auto-translate non-English input to English so all 7 English sources match.
    if original_text and not is_english_text(original_text):
        if llm_adapter is not None and hasattr(llm_adapter, "translate_text"):
            en_text, tr_err = llm_adapter.translate_text(original_text, "en", mode="to_english")
            if tr_err:
                err_claim = _unverified(0, 0, original_text, "archives_history", tr_err)
                return {
                    "review_notice": REVIEW_NOTICE,
                    "sentences": [
                        {
                            "sentence_index": 0,
                            "sentence_text": original_text,
                            "summary_label": err_claim.label,
                            "summary_display_label": err_claim.display_label,
                            "claims": [
                                {
                                    "sentence_index": 0,
                                    "claim_index": 0,
                                    "claim_text": original_text,
                                    "label": err_claim.label,
                                    "display_label": err_claim.display_label,
                                    "reason": err_claim.reason,
                                    "detected_domain": err_claim.detected_domain,
                                    "out_of_scope": False,
                                    "citation": None,
                                    "mismatches": [],
                                    "rewrite_text": err_claim.rewrite_text,
                                    "review_notice": REVIEW_NOTICE,
                                    "from_cache": False,
                                    "saved_result_at": None,
                                    "translated_query": None,
                                    "translated_summary": None,
                                }
                            ],
                        }
                    ],
                }
            if en_text:
                check_text = en_text
                translated_input_en = en_text

    sentences_out: list[dict[str, Any]] = []
    for s_idx, sent in enumerate(split_sentences(check_text)):
        claims_out: list[VerifiedClaim] = []
        for c_idx, claim_text in enumerate(split_claims(sent)):
            verdict = verify_single_claim(
                s_idx,
                c_idx,
                claim_text,
                search_adapter=search_adapter,
                saved_search_adapter=saved_search_adapter,
                saved_results_path=saved_results_path,
                secondary_search_adapter=secondary_search_adapter,
                llm_adapter=llm_adapter,
                cache=cache,
            )
            tr_summary: Optional[str] = None
            if (
                target_lang != "en"
                and verdict.citation
                and verdict.label in {"documented", "local_tradition", "conflicts_with_record", "secondary_reference"}
                and llm_adapter is not None
                and hasattr(llm_adapter, "translate_text")
            ):
                base_note = (
                    f"{verdict.display_label}: {verdict.citation.get('source_name', 'Approved source')} states: "
                    f"{verdict.citation.get('excerpt', '')}"
                )
                tr_text, note_err = llm_adapter.translate_text(base_note, target_lang, mode="to_local")
                if not note_err and tr_text:
                    tr_summary = tr_text

            claims_out.append(
                VerifiedClaim(
                    sentence_index=verdict.sentence_index,
                    claim_index=verdict.claim_index,
                    claim_text=original_text if translated_input_en and len(split_sentences(check_text)) == 1 and len(split_claims(sent)) == 1 else verdict.claim_text,
                    label=verdict.label,
                    display_label=verdict.display_label,
                    reason=verdict.reason,
                    detected_domain=verdict.detected_domain,
                    out_of_scope=verdict.out_of_scope,
                    citation=verdict.citation,
                    mismatches=verdict.mismatches,
                    rewrite_text=verdict.rewrite_text,
                    review_notice=verdict.review_notice,
                    from_cache=verdict.from_cache,
                    saved_result_at=verdict.saved_result_at,
                    translated_query=verdict.claim_text if translated_input_en else None,
                    translated_summary=tr_summary,
                )
            )
        labels = [c.label for c in claims_out]
        has_error = any(c.reason in ERROR_REASONS for c in claims_out)
        if not labels:
            summary_code = "unverified"
            summary_display = SIMPLE_LABELS["unverified"]
        elif len(set(labels)) == 1:
            summary_code = labels[0]
            summary_display = (
                ERROR_DISPLAY_LABEL
                if summary_code == "unverified" and has_error
                else claims_out[0].display_label
            )
        else:
            summary_code = "mixed"
            summary_display = SIMPLE_LABELS["mixed"]
        sentences_out.append(
            {
                "sentence_index": s_idx,
                "sentence_text": original_text if translated_input_en and len(split_sentences(check_text)) == 1 else sent,
                "summary_label": summary_code,
                "summary_display_label": summary_display,
                "claims": [
                    {
                        "sentence_index": c.sentence_index,
                        "claim_index": c.claim_index,
                        "claim_text": c.claim_text,
                        "label": c.label,
                        "display_label": c.display_label,
                        "reason": c.reason,
                        "detected_domain": c.detected_domain,
                        "out_of_scope": c.out_of_scope,
                        "citation": c.citation,
                        "mismatches": c.mismatches,
                        "rewrite_text": c.rewrite_text,
                        "review_notice": c.review_notice,
                        "from_cache": c.from_cache,
                        "saved_result_at": c.saved_result_at,
                        "translated_query": c.translated_query,
                        "translated_summary": c.translated_summary,
                    }
                    for c in claims_out
                ],
            }
        )
    return {
        "review_notice": REVIEW_NOTICE,
        "sentences": sentences_out,
    }
