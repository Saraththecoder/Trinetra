"""CSV record import validation and SHA-256 manifest verification."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from .domains import get_domain_ids, validate_archive_org_item_url
from .engine.models import RECORD_LABELS
from .engine.normalize import normalize_text

REQUIRED_COLUMNS = (
    "site_id",
    "language",
    "record_ref",
    "label",
    "claim_text",
    "source_name",
    "excerpt",
    "licence",
)

_SITE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_LANG_RE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ValidatedCsvResult:
    file_sha256: str
    manifest_verified: bool
    row_count: int
    accepted_rows: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    contains_fixture: bool


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_file_against_manifest(
    filename: str,
    file_sha256: str,
    manifest_path: Path,
) -> bool:
    """Return True if filename matches a manifest entry with identical SHA-256."""
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    base = Path(filename).name
    for entry in manifest.get("files", []):
        entry_path = entry.get("path", "")
        if Path(entry_path).name == base or entry_path == filename:
            return entry.get("sha256", "").lower() == file_sha256.lower()
    return False


def _is_safe_http_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in {"true", "1", "yes"}


def validate_records_csv(
    data: bytes,
    *,
    filename: str,
    max_bytes: int,
    max_rows: int,
    allow_fixtures: bool,
    manifest_path: Path,
) -> ValidatedCsvResult:
    """Validate uploaded CSV bytes and return accepted draft rows + row errors."""
    if len(data) == 0:
        return ValidatedCsvResult(
            file_sha256=sha256_bytes(data),
            manifest_verified=False,
            row_count=0,
            accepted_rows=[],
            errors=[{"row": 0, "field": "file", "message": "CSV file is empty."}],
            contains_fixture=False,
        )
    if len(data) > max_bytes:
        return ValidatedCsvResult(
            file_sha256=sha256_bytes(data),
            manifest_verified=False,
            row_count=0,
            accepted_rows=[],
            errors=[
                {
                    "row": 0,
                    "field": "file",
                    "message": f"CSV exceeds max size of {max_bytes} bytes.",
                }
            ],
            contains_fixture=False,
        )

    file_hash = sha256_bytes(data)
    manifest_ok = verify_file_against_manifest(filename, file_hash, manifest_path)

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ValidatedCsvResult(
            file_sha256=file_hash,
            manifest_verified=manifest_ok,
            row_count=0,
            accepted_rows=[],
            errors=[{"row": 0, "field": "file", "message": "CSV must be valid UTF-8."}],
            contains_fixture=False,
        )

    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
    missing = [col for col in REQUIRED_COLUMNS if col not in headers]
    if missing:
        return ValidatedCsvResult(
            file_sha256=file_hash,
            manifest_verified=manifest_ok,
            row_count=0,
            accepted_rows=[],
            errors=[
                {
                    "row": 0,
                    "field": "header",
                    "message": f"Missing required column(s): {', '.join(missing)}.",
                }
            ],
            contains_fixture=False,
        )

    accepted: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    valid_domains = get_domain_ids()
    contains_fixture = False
    row_count = 0

    for idx, raw_row in enumerate(reader, start=2):  # 1 = header row
        row_count += 1
        if row_count > max_rows:
            errors.append(
                {
                    "row": idx,
                    "field": "file",
                    "message": f"CSV exceeds max row limit of {max_rows}.",
                }
            )
            row_count -= 1
            break

        def _val(key: str) -> str:
            return (raw_row.get(key) or "").strip()

        row_errors: list[dict[str, Any]] = []
        site_id = _val("site_id")
        language = _val("language") or "en"
        record_ref = _val("record_ref")
        label = _val("label")
        claim_text = _val("claim_text")
        aliases_raw = _val("aliases")
        source_name = _val("source_name")
        source_url = _val("source_url") or None
        archive_ref = _val("archive_ref") or None
        excerpt = _val("excerpt")
        licence = _val("licence")
        reviewer = _val("reviewer") or None
        domain = _val("domain") or None
        sha256_raw = _val("sha256").lower()
        is_fixture = _parse_bool(_val("is_fixture"))

        if not _SITE_RE.match(site_id):
            row_errors.append({"row": idx, "field": "site_id", "message": "Invalid site_id slug."})
        if not _LANG_RE.match(language):
            row_errors.append({"row": idx, "field": "language", "message": "Invalid language code."})
        if not record_ref:
            row_errors.append({"row": idx, "field": "record_ref", "message": "record_ref is required."})
        if label not in RECORD_LABELS:
            row_errors.append(
                {
                    "row": idx,
                    "field": "label",
                    "message": f"label must be one of {sorted(RECORD_LABELS)}.",
                }
            )
        if not claim_text:
            row_errors.append({"row": idx, "field": "claim_text", "message": "claim_text is required."})
        if not source_name:
            row_errors.append({"row": idx, "field": "source_name", "message": "source_name is required."})
        if not source_url and not archive_ref:
            row_errors.append(
                {
                    "row": idx,
                    "field": "source_url",
                    "message": "Provide at least one of source_url or archive_ref.",
                }
            )
        if source_url and not _is_safe_http_url(source_url):
            row_errors.append(
                {
                    "row": idx,
                    "field": "source_url",
                    "message": "source_url must start with http:// or https://.",
                }
            )
        elif source_url:
            ia_err = validate_archive_org_item_url(source_url)
            if ia_err:
                row_errors.append({"row": idx, "field": "source_url", "message": ia_err})
        if domain and domain not in valid_domains:
            row_errors.append(
                {
                    "row": idx,
                    "field": "domain",
                    "message": f"domain must be one of {sorted(valid_domains)}.",
                }
            )
        if domain == "mythology_oral_tradition" and label == "documented":
            row_errors.append(
                {
                    "row": idx,
                    "field": "label",
                    "message": (
                        "Records from mythology_oral_tradition can support "
                        "local_tradition (or conflicts_with_record), never documented."
                    ),
                }
            )
        if not excerpt:
            row_errors.append({"row": idx, "field": "excerpt", "message": "excerpt is required."})
        if not licence:
            row_errors.append({"row": idx, "field": "licence", "message": "licence is required."})
        if sha256_raw and not _SHA256_RE.match(sha256_raw):
            row_errors.append(
                {
                    "row": idx,
                    "field": "sha256",
                    "message": "sha256 must be 64 lowercase hex characters.",
                }
            )
        if is_fixture and not allow_fixtures:
            row_errors.append(
                {
                    "row": idx,
                    "field": "is_fixture",
                    "message": "Fixture records (is_fixture=true) are blocked in production.",
                }
            )

        if row_errors:
            errors.extend(row_errors)
            continue

        contains_fixture = contains_fixture or is_fixture
        aliases = [a.strip() for a in aliases_raw.split("|") if a.strip()]
        record_sha = sha256_raw or sha256_bytes(excerpt.encode("utf-8"))
        accepted.append(
            {
                "site_id": site_id,
                "language": language,
                "record_ref": record_ref,
                "label": label,
                "claim_text": claim_text,
                "claim_normalized": normalize_text(claim_text),
                "aliases": aliases,
                "source_name": source_name,
                "source_url": source_url,
                "archive_ref": archive_ref,
                "excerpt": excerpt,
                "licence": licence,
                "reviewer": reviewer,
                "domain": domain,
                "sha256": record_sha,
                "is_fixture": is_fixture,
                "status": "draft",  # Always start as draft; auditor must review/approve.
            }
        )

    return ValidatedCsvResult(
        file_sha256=file_hash,
        manifest_verified=manifest_ok,
        row_count=row_count,
        accepted_rows=accepted,
        errors=errors,
        contains_fixture=contains_fixture,
    )
