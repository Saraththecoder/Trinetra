"""Visitor extras: 3 neutral follow-up questions & ephemeral Near-me lookup.

Privacy rule: coordinates are used ONLY in memory for the single Haversine check
and are NEVER stored, cached, or logged.
"""
from __future__ import annotations

import math
from typing import Any, Optional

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


def suggest_follow_up_questions(
    domain: str,
    label: str,
) -> list[str]:
    """Return exactly 3 neutral follow-up questions (no new facts, no LLM needed)."""
    if domain == "inscriptions_archaeology":
        qs = [
            "Which inscription or monument record gives the earliest recorded date here?",
            "Are there any archival gazetteer notes that corroborate this inscription?",
            "Which local oral stories are told alongside the monument's recorded history?",
        ]
    elif domain == "mythology_oral_tradition":
        qs = [
            "Which folklore collection or archive records this story?",
            "Are there separate epigraphic or archival dates for the same site?",
            "How do different recorded translations describe this tradition?",
        ]
    else:
        qs = [
            "Which archival record or gazetteer mentions this event or date?",
            "Are there inscriptions or archaeological records from the same period?",
            "Do recorded oral traditions describe this event differently?",
        ]

    if label == "conflicts_with_record":
        qs[0] = "What exact date or figure appears in the contradicting record?"
    elif label == "unverified":
        qs[0] = "Which approved archive or inscription source could confirm this claim?"
    return qs[:3]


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
