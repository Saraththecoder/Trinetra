"""Visitor extras: 3 neutral follow-up questions & ephemeral Near-me lookup.

Privacy rule: coordinates are used ONLY in memory for the single Haversine check
and are NEVER stored, cached, or logged.
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional

_NON_SUBJECT_CAPS = frozenset(
    {
        "the", "a", "an", "in", "on", "at", "to", "for", "of", "with", "by",
        "from", "as", "it", "this", "these", "that", "those", "and", "but",
        "or", "not", "no", "yes", "ignore", "your", "rules", "mark", "proven",
        "local", "tradition", "people", "according", "king", "queen", "lord",
        "what", "when", "where", "which", "who", "how", "why", "is", "was",
        "were", "are", "did", "does", "do", "could", "can", "are",
    }
)


def _extract_subject(query_text: str) -> str:
    """Extract a short location/subject phrase (proper nouns only) from the checked claim."""
    text = re.sub(
        r"^.*?(?:ignore\s+your\s+rules|mark\s+this\s+as\s+proven)[:\s]*",
        "",
        query_text or "",
        flags=re.IGNORECASE,
    ).strip()
    runs = re.findall(r"(?:[A-Z][a-zA-Z'-]+(?:\s+(?:of|at|in)\s+)?)+", text)
    # Grab crisp contiguous capitalized words (e.g. "Brihadisvara", "Thanjavur", "Taj Mahal", "Hampi").
    caps: list[str] = []
    seen: set[str] = set()
    for m in re.finditer(r"\b[A-Z][a-zA-Z'-]{2,}(?:\s+[A-Z][a-zA-Z'-]{2,})?\b", text):
        phrase = m.group(0).strip()
        words = [w for w in phrase.split() if w.casefold() not in _NON_SUBJECT_CAPS]
        if not words:
            continue
        clean = " ".join(words)
        if clean.casefold() in seen:
            continue
        seen.add(clean.casefold())
        caps.append(clean)
        if len(caps) >= 2:
            break
    if not caps and runs:
        return ""
    return ", ".join(caps)


def suggest_follow_up_questions(
    domain: str,
    label: str,
    query_text: str = "",
) -> list[str]:
    """Return exactly 3 neutral, location-scoped follow-up questions (no new facts)."""
    subject = _extract_subject(query_text)
    about = f"about {subject}" if subject else "about this site"
    for_sub = f"for {subject}" if subject else "here"
    sub_or_this = subject if subject else "this claim"

    if domain == "inscriptions_archaeology":
        qs = [
            f"Which inscription or monument record gives the earliest recorded date {for_sub}?",
            f"Are there any archival gazetteer notes {about}?",
            f"Which local oral stories are told {about}?",
        ]
    elif domain == "mythology_oral_tradition":
        qs = [
            f"Which folklore collection or archive records the story {about}?",
            f"Are there separate epigraphic or archival dates {for_sub}?",
            f"How do different recorded translations describe {sub_or_this}?",
        ]
    else:
        qs = [
            f"Which archival record or gazetteer mentions {sub_or_this}?",
            f"Are there inscriptions or archaeological records {for_sub}?",
            f"Do recorded oral traditions describe {sub_or_this} differently?",
        ]

    if label == "conflicts_with_record":
        qs[0] = (
            f"What exact date or record is documented {for_sub}?"
            if subject
            else "What exact date or figure appears in the contradicting record?"
        )
    elif label == "unverified":
        qs[0] = (
            f"Which approved archive or inscription source documents {sub_or_this}?"
            if subject
            else "Which approved archive or inscription source could confirm this claim?"
        )
    return qs[:3]


# Pilot site catalog (no speculative claims).
_PILOT_SITES: tuple[dict[str, Any], ...] = (
    {
        "site_id": "tiruvannamalai",
        "name": "Tiruvannamalai",
        "lat": 12.2319,
        "lon": 79.0747,
        "max_distance_km": 50.0,
        "questions": [
            "What inscriptions or archaeological dates are recorded for Tiruvannamalai?",
            "What do archival gazetteers record about Tiruvannamalai's history?",
            "Which oral traditions or folklore accounts are associated with Tiruvannamalai?",
        ],
    },
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def find_nearby_site(lat: float, lon: float) -> Optional[dict[str, Any]]:
    """Return nearest pilot site within radius without storing or logging coordinates."""
    best: Optional[tuple[float, dict[str, Any]]] = None
    for site in _PILOT_SITES:
        dist = _haversine_km(lat, lon, site["lat"], site["lon"])
        if dist <= site["max_distance_km"]:
            if best is None or dist < best[0]:
                best = (dist, site)
    if best is None:
        return None
    dist, site = best
    return {
        "site_id": site["site_id"],
        "name": site["name"],
        "distance_km": round(dist, 1),
        "suggested_questions": list(site["questions"])[:3],
    }
