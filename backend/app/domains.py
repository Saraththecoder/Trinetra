"""Citation domain registry and URL policy validation."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from .config import ROOT_DIR

DOMAINS_PATH = ROOT_DIR / "data" / "citation_domains.json"
_ARCHIVE_ITEM_RE = re.compile(r"^/details/([A-Za-z0-9._-]+)(?:/.*)?$")


def load_domains_registry(path: Path = DOMAINS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def get_domain_ids(path: Path = DOMAINS_PATH) -> frozenset[str]:
    return frozenset(d["id"] for d in load_domains_registry(path).get("domains", []))


def get_domain(domain_id: str, path: Path = DOMAINS_PATH) -> Optional[dict[str, Any]]:
    for d in load_domains_registry(path).get("domains", []):
        if d["id"] == domain_id:
            return d
    return None


def validate_archive_org_item_url(url: str) -> Optional[str]:
    """Return error message if an archive.org URL is not an item-level /details/<id> URL."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in {"archive.org", "www.archive.org"}:
        if not _ARCHIVE_ITEM_RE.match(parsed.path):
            return (
                "Internet Archive URLs must use an item-level identifier "
                "(https://archive.org/details/<identifier>)."
            )
    return None


def extract_archive_org_identifier(url: str) -> Optional[str]:
    parsed = urlparse(url)
    if (parsed.hostname or "").lower() not in {"archive.org", "www.archive.org"}:
        return None
    m = _ARCHIVE_ITEM_RE.match(parsed.path)
    return m.group(1) if m else None
