"""In-memory repository for LOCAL_DEMO_MODE (blocked in production).

Loads ONLY the obviously fictional TEST DATA fixtures from data/fixtures/fictional_records.csv.
Zero real historical facts. Not for production use.
"""
from __future__ import annotations

import csv
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .engine.models import RecordInput
from .engine.normalize import normalize_text
from .engine.verdict import sentence_summary
from .errors import AppError

DEMO_JWT_SECRET = secrets.token_urlsafe(32)


def _load_fixture_csv(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return records
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rid = str(uuid.uuid4())
            aliases = [a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()]
            claim_text = (row.get("claim_text") or "").strip()
            label = (row.get("label") or "").strip()
            domain = (row.get("domain") or "").strip() or (
                "mythology_oral_tradition" if label == "local_tradition" else "archives_history"
            )
            records[rid] = {
                "id": rid,
                "site_id": (row.get("site_id") or "").strip(),
                "language": (row.get("language") or "en").strip(),
                "record_ref": (row.get("record_ref") or "").strip(),
                "version": 1,
                "label": label,
                "domain": domain,
                "claim_text": claim_text,
                "claim_normalized": normalize_text(claim_text),
                "aliases": aliases,
                "source_name": (row.get("source_name") or "").strip(),
                "source_url": (row.get("source_url") or "").strip() or None,
                "archive_ref": (row.get("archive_ref") or "").strip() or None,
                "excerpt": (row.get("excerpt") or "").strip(),
                "licence": (row.get("licence") or "").strip(),
                "reviewer": (row.get("reviewer") or "").strip() or None,
                "last_reviewed": (row.get("last_reviewed") or "").strip() or None,
                "sha256": (row.get("sha256") or "").strip().lower(),
                "status": "reviewed",
                "is_fixture": True,
                "review_note": "TEST DATA fixture loaded for local demo.",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
    return records


class LocalDemoRepository:
    def __init__(self, fixture_csv: Path) -> None:
        self.roles = {
            "demo-guide": {"role": "guide", "site_id": "tiruvannamalai"},
            "demo-auditor": {"role": "auditor", "site_id": "tiruvannamalai"},
        }
        self.records: dict[str, dict[str, Any]] = _load_fixture_csv(fixture_csv)
        self.sources: dict[str, dict[str, Any]] = {}
        real_candidates = [
            ("inscriptions_archaeology", "Bharat SHRI (ASI)", "https://bharatshri.asi.gov.in/", "Epigraphy, dates, monument records. Import via CSV; no runtime scraping.", "Pending human verification per item"),
            ("inscriptions_archaeology", "UNESCO World Heritage Centre", "https://whc.unesco.org/en/statesparties/in/", "Monument dossiers. Import verbatim excerpts via CSV.", "Pending human verification per item"),
            ("inscriptions_archaeology", "Verified epigraphy/monument corpus (human-selected)", None, "Specific source to be chosen by a human auditor.", "Pending human verification per item"),
            ("archives_history", "Abhilekh Patal (National Archives of India)", "https://abhilekh-patal.in/", "Gazetteers, archival records, historical context.", "Pending human verification per item"),
            ("archives_history", "Indian Culture Portal", "https://indianculture.gov.in/", "Archival records and historical context.", "Pending human verification per item"),
            ("archives_history", "Internet Archive", "https://archive.org/", "Cite the specific item (/details/<id>) and its original publication, not the website.", "Pending human verification per item"),
            ("mythology_oral_tradition", "Internet Sacred Text Archive", "https://sacred-texts.com/categories/hinduism", "Folklore and translations. Supports local_tradition only, NEVER documented.", "Pending human verification per item"),
            ("mythology_oral_tradition", "IGNCA archives and collections", "https://ignca.gov.in/archives/", "Folklore, oral accounts, audio-visual collections. Supports local_tradition only, NEVER documented.", "Pending human verification per item"),
            ("mythology_oral_tradition", "Verified ethnography/folklore library (human-selected)", None, "Specific source to be chosen by a human auditor. Supports local_tradition only, NEVER documented.", "Pending human verification per item"),
        ]
        now_init = datetime.now(timezone.utc).isoformat()
        for domain, name, url, notes, licence in real_candidates:
            sid = str(uuid.uuid4())
            self.sources[sid] = {
                "id": sid,
                "domain": domain,
                "source_name": name,
                "base_url": url,
                "access_notes": notes,
                "licence": licence,
                "status": "candidate",
                "approved_by": None,
                "approved_at": None,
                "is_fixture": False,
                "updated_at": now_init,
            }
        # Clearly marked fictional TEST DATA sources approved solely for local demo fixtures.
        for domain, name in [
            ("archives_history", "Fictional Test Registry (TEST DATA ONLY)"),
            ("mythology_oral_tradition", "Fictional Oral Notes (TEST DATA ONLY)"),
            ("inscriptions_archaeology", "Fictional Inscription Record (TEST DATA ONLY)"),
            ("mythology_oral_tradition", "Fictional Folklore Collection (TEST DATA ONLY)"),
        ]:
            sid = str(uuid.uuid4())
            self.sources[sid] = {
                "id": sid,
                "domain": domain,
                "source_name": name,
                "base_url": "https://example.invalid/",
                "access_notes": "TEST DATA ONLY — fictional local demo fixture source.",
                "licence": "CC0-1.0 (TEST DATA)",
                "status": "approved",
                "approved_by": "test-auditor-fixture",
                "approved_at": now_init,
                "is_fixture": True,
                "updated_at": now_init,
            }
        self.history: dict[str, list[dict[str, Any]]] = {}
        now = datetime.now(timezone.utc).isoformat()
        for rid, rec in self.records.items():
            self.history[rid] = [
                {
                    "id": str(uuid.uuid4()),
                    "record_id": rid,
                    "site_id": rec["site_id"],
                    "record_ref": rec["record_ref"],
                    "action": "reviewed",
                    "actor_id": "test-auditor-fixture",
                    "note": "Seeded fictional TEST DATA fixture.",
                    "created_at": now,
                }
            ]
        self.scripts: dict[str, dict[str, Any]] = {}

    def ping(self) -> bool:
        return True

    def get_user_role(self, user_id: str) -> Optional[dict[str, Any]]:
        return self.roles.get(user_id)

    def _source_status_by_name(self, source_name: str) -> str:
        for s in self.sources.values():
            if s["source_name"] == source_name:
                return s["status"]
        return "candidate"

    def list_sources(self, *, allow_fixtures: bool) -> list[dict[str, Any]]:
        out = []
        for s in self.sources.values():
            if s.get("is_fixture") and not allow_fixtures:
                continue
            count = sum(
                1
                for r in self.records.values()
                if r["source_name"] == s["source_name"] and (allow_fixtures or not r["is_fixture"])
            )
            item = dict(s)
            item["record_count"] = count
            out.append(item)
        out.sort(key=lambda x: (x["domain"], x.get("is_fixture", False), x["source_name"]))
        return out

    def review_source(
        self,
        *,
        source_id: str,
        status: str,
        approved_by: str,
        base_url: Optional[str],
        licence: Optional[str],
        access_notes: Optional[str],
    ) -> dict[str, Any]:
        s = self.sources.get(source_id)
        if not s:
            raise AppError(404, "NOT_FOUND", "Source not found.")
        s["status"] = status
        if base_url is not None:
            s["base_url"] = base_url
        if licence is not None:
            s["licence"] = licence
        if access_notes is not None:
            s["access_notes"] = access_notes
        now = datetime.now(timezone.utc).isoformat()
        s["approved_by"] = approved_by if status == "approved" else None
        s["approved_at"] = now if status == "approved" else None
        s["updated_at"] = now
        return dict(s)

    def load_reviewed_records(self, site_id: str, language: str, allow_fixtures: bool) -> list[RecordInput]:
        out: list[RecordInput] = []
        for r in self.records.values():
            if r["site_id"] == site_id and r["language"] == language and r["status"] == "reviewed":
                if allow_fixtures or not r["is_fixture"]:
                    out.append(
                        RecordInput(
                            id=r["id"],
                            site_id=r["site_id"],
                            language=r["language"],
                            record_ref=r["record_ref"],
                            version=r["version"],
                            label=r["label"],
                            claim_text=r["claim_text"],
                            aliases=tuple(r["aliases"]),
                            source_name=r["source_name"],
                            source_url=r["source_url"],
                            archive_ref=r["archive_ref"],
                            excerpt=r["excerpt"],
                            licence=r["licence"],
                            reviewer=r["reviewer"],
                            last_reviewed=r["last_reviewed"],
                            sha256=r["sha256"],
                            status=r["status"],
                            is_fixture=r["is_fixture"],
                            domain=r.get("domain") or "archives_history",
                            source_status=self._source_status_by_name(r["source_name"]),
                        )
                    )
        return out

    def list_records(self, *, site_id, language, status, allow_fixtures, is_auditor):
        rows = []
        for r in self.records.values():
            if not allow_fixtures and r["is_fixture"]:
                continue
            if site_id and r["site_id"] != site_id:
                continue
            if language and r["language"] != language:
                continue
            if not is_auditor and r["status"] != "reviewed":
                continue
            if is_auditor and status and r["status"] != status:
                continue
            rows.append(dict(r))
        return rows

    def create_import_batch_and_records(
        self,
        *,
        site_id,
        language,
        filename,
        file_sha256,
        manifest_verified,
        row_count,
        accepted_rows,
        errors,
        is_fixture,
        imported_by,
    ):
        ids: list[str] = []
        now = datetime.now(timezone.utc).isoformat()
        for r in accepted_rows:
            rid = str(uuid.uuid4())
            rec = dict(r)
            rec.update({"id": rid, "version": 1, "last_reviewed": None, "status": "draft", "updated_at": now})
            self.records[rid] = rec
            self.history.setdefault(rid, []).append(
                {
                    "id": str(uuid.uuid4()),
                    "record_id": rid,
                    "site_id": rec["site_id"],
                    "record_ref": rec["record_ref"],
                    "action": "created",
                    "actor_id": imported_by,
                    "note": f"Imported from {filename}",
                    "created_at": now,
                }
            )
            ids.append(rid)
        return {
            "batch_id": str(uuid.uuid4()),
            "manifest_verified": manifest_verified,
            "file_sha256": file_sha256,
            "row_count": row_count,
            "accepted_count": len(ids),
            "rejected_count": row_count - len(ids),
            "record_ids": ids,
            "errors": errors,
        }

    def review_record(self, *, record_id, action, reviewer, reviewed_by, note, superseded_by, allow_fixtures):
        rec = self.records.get(record_id)
        if not rec:
            raise AppError(404, "NOT_FOUND", "Record not found.")
        if rec["is_fixture"] and not allow_fixtures:
            raise AppError(403, "FIXTURE_BLOCKED", "Fixture records are blocked in production.")
        now = datetime.now(timezone.utc).isoformat()
        rec["status"] = {"approve": "reviewed", "reject": "rejected", "supersede": "superseded"}[action]
        rec["reviewer"] = reviewer
        rec["reviewed_by"] = reviewed_by
        rec["last_reviewed"] = now
        rec["review_note"] = note
        rec["superseded_by"] = superseded_by
        rec["updated_at"] = now
        self.history.setdefault(record_id, []).append(
            {
                "id": str(uuid.uuid4()),
                "record_id": record_id,
                "site_id": rec["site_id"],
                "record_ref": rec["record_ref"],
                "action": rec["status"],
                "actor_id": reviewed_by,
                "note": note,
                "created_at": now,
            }
        )
        return dict(rec)

    def get_record_history(self, record_id: str):
        return list(reversed(self.history.get(record_id, [])))

    def save_script_check(self, *, user_id, title, raw_script, result):
        sid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        sentences = []
        for s in result.sentences:
            claims = []
            for c in s.claims:
                claims.append(
                    {
                        "id": str(uuid.uuid4()),
                        "sentence_index": c.sentence_index,
                        "claim_index": c.claim_index,
                        "sentence_text": c.sentence_text,
                        "claim_text": c.claim_text,
                        "claim_normalized": c.claim_normalized,
                        "label": c.label,
                        "match_method": c.match_method,
                        "verdict_status": c.verdict_status,
                        "record_id": c.record_id,
                        "citation": c.citation,
                        "near_matches": c.near_matches,
                        "mismatches": c.mismatches,
                        "quoted_evidence": c.quoted_evidence,
                        "rewrite_template": c.rewrite_template,
                        "rewrite_text": c.rewrite_text,
                    }
                )
            sentences.append(
                {
                    "sentence_index": s.sentence_index,
                    "sentence_text": s.sentence_text,
                    "summary_label": s.summary_label,
                    "claims": claims,
                }
            )
        doc = {
            "id": sid,
            "site_id": result.site_id,
            "language": result.language,
            "title": title,
            "raw_script": raw_script,
            "status": "draft",
            "has_fixture_evidence": result.has_fixture_evidence,
            "test_data": result.has_fixture_evidence,
            "live_llm_enabled": result.live_llm_enabled,
            "created_by": user_id,
            "approved_by": None,
            "approved_at": None,
            "created_at": now,
            "updated_at": now,
            "sentences": sentences,
        }
        self.scripts[sid] = doc
        return doc

    def list_scripts(self, *, user_id, is_auditor):
        return [s for s in self.scripts.values() if is_auditor or s["created_by"] == user_id]

    def get_script(self, script_id, *, user_id, is_auditor):
        s = self.scripts.get(script_id)
        if not s:
            raise AppError(404, "NOT_FOUND", "Script not found.")
        if not is_auditor and s["created_by"] != user_id:
            raise AppError(403, "FORBIDDEN", "You do not have access to this script.")
        return s

    def update_script_claim(self, *, script_id, claim_id, user_id, is_auditor, rewrite_text, verdict_action):
        s = self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)
        for sent in s["sentences"]:
            for c in sent["claims"]:
                if c["id"] == claim_id:
                    if verdict_action is not None and c["match_method"] in {"llm_entailment", "grounded_search"} and not is_auditor:
                        raise AppError(403, "FORBIDDEN", "Only auditors may approve or reject AI/grounded suggestions.")
                    if rewrite_text is not None:
                        c["rewrite_text"] = rewrite_text
                    if verdict_action == "approve":
                        c["verdict_status"] = "approved"
                    elif verdict_action == "reject":
                        c["verdict_status"] = "rejected"
                        if c["match_method"] in {"llm_entailment", "grounded_search"}:
                            c["label"] = "unverified"
                            c["citation"] = None
                    sent["summary_label"] = sentence_summary([x["label"] for x in sent["claims"]])
                    return c
        raise AppError(404, "NOT_FOUND", "Claim not found.")

    def approve_script(self, *, script_id, user_id, is_auditor):
        s = self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)
        for sent in s["sentences"]:
            for c in sent["claims"]:
                if c["verdict_status"] == "suggested":
                    raise AppError(
                        409,
                        "UNRESOLVED_SUGGESTIONS",
                        "An auditor must approve or reject all LLM suggestions before approving the script.",
                    )
        s["status"] = "approved"
        s["approved_by"] = user_id
        s["approved_at"] = datetime.now(timezone.utc).isoformat()
        return s

    def create_share_token(self, *, script_id: str, user_id: str, is_auditor: bool, token: str) -> dict[str, Any]:
        s = self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)
        share_token = s.get("share_token") or token
        s["share_token"] = share_token
        s["shared_at"] = s.get("shared_at") or datetime.now(timezone.utc).isoformat()
        return {"script_id": script_id, "share_token": share_token, "share_path": f"/?share={share_token}"}

    def get_shared_script(self, share_token: str) -> dict[str, Any]:
        for s in self.scripts.values():
            if s.get("share_token") == share_token:
                return dict(s)
        raise AppError(404, "NOT_FOUND", "Shared script not found.")
