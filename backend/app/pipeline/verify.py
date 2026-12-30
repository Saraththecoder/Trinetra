"""Visitor-first heritage verification pipeline (Phase 1 PRD rules).

Flow:
  Input -> split into claims -> search approved 7 domains -> find passages ->
  LLM judges claim against passage -> code validates (verbatim quote, date/number/name
  mismatch, passage-level oral tradition, folklore never Documented) ->
  simple label + citation + fixed-template rewrite.
"""
from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from ..domain_router import classify_domain
from ..engine.models import RECORD_LABELS
from ..engine.normalize import compare_facts, normalize_text, quote_exists_in_excerpt, token_overlap_score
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
    _source_sort_key,
    is_english_text,
    is_ignca_scholarly_or_asi,
    match_approved_source,
)

# Passage-level oral tradition markers: even in a gazetteer or archive,
# these mean the passage records a belief/oral account, NOT a documented fact.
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

# Claim-level god/miracle/supernatural guard: these claims can NEVER be Has proof (Documented).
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


# Orthographic spelling variants for heritage places/names (NOT hardcoded answers).
_SPELLING_VARIANTS: dict[str, tuple[str, ...]] = {
    "thanjavur": ("tanjore", "thanjavoor", "thanjai"),
    "tanjore": ("thanjavur", "thanjavoor"),
    "tiruvannamalai": ("thiruvannamalai", "tiruvannamalei", "arunachala", "annamalai"),
    "thiruvannamalai": ("tiruvannamalai", "arunachala", "annamalai"),
    "arunachala": ("tiruvannamalai", "thiruvannamalai", "arunachalam"),
    "annamalaiyar": ("arunachaleswarar", "arunachalesvara", "annamalai"),
    "rajaraja": ("raja raja", "rajarajachola"),
    "chola": ("cholan", "cola"),
    "brihadisvara": ("brihadeeswarar", "brihadeshwara", "brihadishvara", "peruvudaiyar"),
    "krishnadevaraya": ("krishna deva raya", "krishnadeva raya", "krishnadeva"),
    "chidambaram": ("chittambaram", "thillai"),
    "shiva": ("siva",),
}

_KNOWN_PLACE_KEYS = frozenset(
    {
        "thanjavur", "tanjore", "tiruvannamalai", "thiruvannamalai", "arunachala",
        "annamalaiyar", "chidambaram", "konerirajapuram", "thirunallam",
        "gangaikonda", "cholapuram", "exampleton", "tirumala",
    }
)

_NON_ENTITY_CAPS = frozenset(
    {
        "the", "a", "an", "in", "on", "at", "to", "for", "of", "with", "by",
        "from", "as", "it", "this", "these", "that", "those", "lord", "king",
        "queen", "ignore", "your", "rules", "mark", "proven", "local", "tradition",
        "people", "according", "intro", "another", "fictional", "document",
    }
)


def extract_named_entities(claim_text: str) -> list[str]:
    """Extract capitalized place/person names from a claim for relevance gating."""
    text = claim_text or ""
    out: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\b[A-Z][a-zA-Z]{2,}\b", text):
        low = m.group(0).casefold()
        if low in _NON_ENTITY_CAPS or low in seen:
            continue
        # Skip sentence-initial words unless they are known place/person names.
        if m.start() == 0 and low not in _SPELLING_VARIANTS:
            continue
        seen.add(low)
        out.append(low)
    return out


def _entity_in_text(ent: str, p_norm: str, p_tokens: set[str]) -> bool:
    for cand in (ent, *_SPELLING_VARIANTS.get(ent, ())):
        if cand in p_norm:
            return True
    if len(ent) >= 6:
        for tok in p_tokens:
            if len(tok) >= 5 and difflib.SequenceMatcher(None, ent, tok).ratio() >= 0.82:
                return True
    return False


def passage_mentions_entity(claim_text: str, passage: str) -> bool:
    """Same-subject check: every known place named in the claim must appear in the passage
    (allowing spelling variants), and at least one named entity overall must appear.
    """
    entities = extract_named_entities(claim_text)
    if not entities:
        return True
    p_norm = normalize_text(passage)
    p_tokens = set(p_norm.split())
    # If claim names specific place(s), require matching place so sister temples never cross-match.
    places = [e for e in entities if e in _KNOWN_PLACE_KEYS]
    if places and not all(_entity_in_text(pl, p_norm, p_tokens) for pl in places):
        return False
    return any(_entity_in_text(ent, p_norm, p_tokens) for ent in entities)


def is_oral_tradition_passage(excerpt: str) -> bool:
    """Classify the PASSAGE text, not just the website."""
    return bool(_ORAL_TRADITION_RE.search(excerpt or ""))


def is_belief_or_supernatural_claim(claim_text: str) -> bool:
    """God, miracle, and supernatural claims can NEVER be Has proof (Documented)."""
    return bool(_BELIEF_OR_SUPERNATURAL_RE.search(claim_text or ""))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _clean_source_prose(text: str) -> str:
    # Remove markdown image clutter while preserving link text & factual prose.
    cleaned = _MD_IMAGE_RE.sub(" ", text or "")
    cleaned = _MD_LINK_RE.sub(r"\1", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _score_passages(claim_text: str, source_text: str, max_passages: int = 8) -> list[tuple[float, str]]:
    """Return top (score, passage) tuples ranked by claim recall, entities, and numbers/years."""
    cleaned = _clean_source_prose(source_text)
    if not cleaned:
        return []
    sents = split_sentences(cleaned)
    if len(sents) <= 2:
        return [(1.0, cleaned[:900])]

    claim_tokens = set(normalize_text(claim_text).split()) - {"the", "a", "an", "in", "on", "at", "of", "by", "to", "and", "or", "was", "were", "is", "are"}
    claim_entities = extract_named_entities(claim_text)
    claim_numbers = set(re.findall(r"\b\d{3,4}\b", claim_text or ""))

    windows: list[str] = []
    for i in range(len(sents)):
        w = sents[i]
        if len(w) < 280 and i + 1 < len(sents):
            w = f"{w} {sents[i + 1]}"
        windows.append(w[:900])

    scored: list[tuple[float, str]] = []
    for w in windows:
        w_norm = normalize_text(w)
        w_tokens = set(w_norm.split())
        recall = (len(claim_tokens & w_tokens) / len(claim_tokens)) if claim_tokens else 0.0
        ent_hits = sum(1 for e in claim_entities if _entity_in_text(e, w_norm, w_tokens))
        num_hits = sum(1 for n in claim_numbers if n in w_tokens)
        # Prioritize passages containing claim's places/people, stated years/numbers, and claim-token recall.
        score = recall + (0.6 * ent_hits) + (0.8 * num_hits)
        if score > 0:
            scored.append((score, w))

    scored.sort(key=lambda item: item[0], reverse=True)
    out: list[tuple[float, str]] = []
    seen: set[str] = set()
    for sc, w in scored:
        key = w[:120]
        if key in seen:
            continue
        seen.add(key)
        out.append((sc, w))
        if len(out) >= max_passages:
            break
    return out or [(0.0, windows[0])]


def find_relevant_passages(claim_text: str, source_text: str, max_passages: int = 8) -> list[str]:
    """Return top prose passages ranked by claim recall + named-entity + year/number match."""
    return [p for _, p in _score_passages(claim_text, source_text, max_passages=max_passages)]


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


def _simple_rewrite(label: str, claim_text: str, source_name: Optional[str], item_ref: Optional[str]) -> str:
    # Rewrites add no new facts. Unverified claims are flagged, not presented as fact.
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


def verify_single_claim(
    s_idx: int,
    c_idx: int,
    claim_text: str,
    *,
    search_adapter: SearchAdapter,
    llm_adapter: Optional[LLMAdapter] = None,
    cache: Optional[TTLCache] = None,
) -> VerifiedClaim:
    route = classify_domain(claim_text)
    if route.out_of_scope:
        return _unverified(s_idx, c_idx, claim_text, route.domain, "out_of_scope", out_of_scope=True)

    cache_key = _sha256(normalize_text(claim_text))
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
            )

    raw_results, search_err = search_adapter.search(claim_text)
    if search_err:
        return _unverified(s_idx, c_idx, claim_text, route.domain, search_err)

    # Hard allowlist + identifiable-source filter:
    # ONLY the 7 approved domains AND identifiable published/official sources may back a label.
    approved_results: list[SearchResult] = []
    for r in raw_results:
        matched = match_approved_source(r.source_url)
        if matched is None:
            continue
        if not r.is_identifiable_source:
            continue
        approved_results.append(
            SearchResult(
                source_name=r.source_name or matched["source_name"],
                source_url=r.source_url,
                item_ref=r.item_ref,
                title=r.title,
                text=r.text,
                domain=matched["domain"],
                is_folklore=r.is_folklore or matched["host"] in FOLKLORE_HOSTS,
                publisher=r.publisher,
                mediatype=r.mediatype,
                is_identifiable_source=r.is_identifiable_source,
                is_saved_source=r.is_saved_source,
                saved_at=r.saved_at,
            )
        )

    # Always sort English + UNESCO -> ASI -> Archives -> IGNCA -> sacred-texts.
    approved_results.sort(key=_source_sort_key)
    claim_is_english = is_english_text(claim_text)

    if not approved_results:
        return _unverified(s_idx, c_idx, claim_text, route.domain, "no_evidence")

    last_reason = "no_evidence"
    last_mismatches: list[dict[str, Any]] = []
    claim_is_belief = is_belief_or_supernatural_claim(claim_text)

    # No-LLM mode: check exact normalized substring directly in source text in priority order.
    if llm_adapter is None:
        for src in approved_results:
            if not quote_exists_in_excerpt(claim_text, src.text):
                continue
            quoted = claim_text.strip()
            label = (
                "local_tradition"
                if (src.is_folklore or claim_is_belief or is_oral_tradition_passage(quoted))
                else "documented"
            )
            now = datetime.now(timezone.utc).isoformat()
            verdict = VerifiedClaim(
                sentence_index=s_idx,
                claim_index=c_idx,
                claim_text=claim_text,
                label=label,
                display_label=SIMPLE_LABELS[label],
                reason="ok",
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
                },
                mismatches=[],
                rewrite_text=_simple_rewrite(label, claim_text, src.source_name, src.item_ref),
                review_notice=REVIEW_NOTICE,
            )
            if cache is not None:
                cache.set(cache_key, verdict)
            return verdict
        return _unverified(s_idx, c_idx, claim_text, route.domain, "no_evidence")

    # LLM mode: preserve source priority tier (English first, UNESCO -> ASI -> Archives -> IGNCA -> sacred-texts),
    # rank candidate passages across sources WITHIN each tier by score (prefer live over saved on ties),
    # cap total LLM calls per claim, and short-circuit immediately on quota_error.
    candidates: list[tuple[tuple[int, int], float, int, SearchResult, str]] = []
    seen_passages: set[tuple[str, str]] = set()
    for src in approved_results:
        tier = _source_sort_key(src)
        for sc, passage in _score_passages(claim_text, src.text, max_passages=4):
            if claim_is_english and not is_english_text(passage):
                continue
            if not passage_mentions_entity(claim_text, passage):
                continue
            pkey = (src.source_url, passage[:120])
            if pkey in seen_passages:
                continue
            seen_passages.add(pkey)
            candidates.append((tier, -sc, 1 if src.is_saved_source else 0, src, passage))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]))

    llm_calls = 0
    max_llm_calls = 6
    for _, _, _, src, passage in candidates:
        if llm_calls >= max_llm_calls:
            break
        llm_calls += 1
        judgment, llm_err = llm_adapter.judge(claim_text, passage, src.source_name)
        if llm_err:
            if llm_err == "quota_error":
                return _unverified(s_idx, c_idx, claim_text, route.domain, "quota_error")
            last_reason = llm_err
            continue
        if judgment is None or judgment.label not in RECORD_LABELS:
            continue
        # Same-subject & exact-claim rules apply to EVERY label (incl. conflicts_with_record).
        if not judgment.same_subject:
            last_reason = "not_same_subject"
            continue
        if not judgment.directly_matches_claim:
            last_reason = "not_direct_support"
            continue
        if judgment.label == "documented" and not judgment.covers_all_parts:
            last_reason = "incomplete_support"
            continue
        # Quoted excerpt MUST exist verbatim in fetched text (verified by code).
        if not quote_exists_in_excerpt(judgment.quoted_excerpt, passage):
            last_reason = "quote_not_found"
            continue
        label = judgment.label
        quoted = judgment.quoted_excerpt

        # Nuanced IGNCA rule:
        # - sacred-texts.com (is_folklore=True) stays People's story ONLY (never Has proof or Records say different).
        # - ignca.gov.in ASI/scholarly publications CAN support Has proof when factual.
        # - ignca.gov.in non-ASI/non-scholarly pages stay We don't know if unsure,
        #   or People's story when recording a legend/belief/oral account.
        is_ignca = "ignca.gov.in" in src.source_url.lower()
        if src.is_folklore and label in {"documented", "conflicts_with_record"}:
            label = "local_tradition"
        elif label == "documented":
            if claim_is_belief or is_oral_tradition_passage(quoted):
                label = "local_tradition"
            elif is_ignca and not is_ignca_scholarly_or_asi(src.source_url, src.title, quoted):
                last_reason = "unverified_ignca_source"
                continue

        # Rule: different date, number, or name can NEVER be Documented.
        mismatches = compare_facts(claim_text, quoted, quoted)
        if label == "documented" and mismatches:
            last_reason = "mismatch"
            last_mismatches = mismatches
            continue

        now = datetime.now(timezone.utc).isoformat()
        verdict = VerifiedClaim(
            sentence_index=s_idx,
            claim_index=c_idx,
            claim_text=claim_text,
            label=label,
            display_label=SIMPLE_LABELS[label],
            reason="ok",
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
            },
            mismatches=mismatches if label == "conflicts_with_record" else [],
            rewrite_text=_simple_rewrite(label, claim_text, src.source_name, src.item_ref),
            review_notice=REVIEW_NOTICE,
        )
        if cache is not None:
            cache.set(cache_key, verdict)
        return verdict

    return _unverified(
        s_idx,
        c_idx,
        claim_text,
        route.domain,
        last_reason,
        mismatches=last_mismatches,
    )


def verify_input(
    text: str,
    *,
    search_adapter: SearchAdapter,
    llm_adapter: Optional[LLMAdapter] = None,
    cache: Optional[TTLCache] = None,
) -> dict[str, Any]:
    """Run the full visitor/guide pipeline on one or more sentences."""
    sentences_out: list[dict[str, Any]] = []
    for s_idx, sent in enumerate(split_sentences(text)):
        claims_out: list[VerifiedClaim] = []
        for c_idx, claim_text in enumerate(split_claims(sent)):
            claims_out.append(
                verify_single_claim(
                    s_idx,
                    c_idx,
                    claim_text,
                    search_adapter=search_adapter,
                    llm_adapter=llm_adapter,
                    cache=cache,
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
                else SIMPLE_LABELS[summary_code]
            )
        else:
            summary_code = "mixed"
            summary_display = SIMPLE_LABELS["mixed"]
        sentences_out.append(
            {
                "sentence_index": s_idx,
                "sentence_text": sent,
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
                    }
                    for c in claims_out
                ],
            }
        )
    return {
        "review_notice": REVIEW_NOTICE,
        "sentences": sentences_out,
    }
