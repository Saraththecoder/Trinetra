"""API & auth tests for Trinetra FastAPI backend (in-memory fake repo, fictional fixtures)."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine.models import RecordInput, ScriptCheckResult
from app.engine.verdict import sentence_summary
from app.errors import AppError
from app.main import create_app

TEST_JWT_SECRET = "test-only-hs256-secret-key-not-used-in-prod-123456"
FIXTURE_CSV = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "fictional_records.csv"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_token(sub: str, email: str, secret: str = TEST_JWT_SECRET) -> str:
    return jwt.encode(
        {"sub": sub, "email": email, "aud": "authenticated"},
        secret,
        algorithm="HS256",
    )


class FakeRepository:
    def __init__(self, *, healthy: bool = True) -> None:
        self.healthy = healthy
        self.roles = {
            "guide-1": {"role": "guide", "site_id": "tiruvannamalai"},
            "auditor-1": {"role": "auditor", "site_id": "tiruvannamalai"},
        }
        excerpt = (
            "TEST DATA: According to fictional ledger entry 1, the fictional "
            "Clocktower of Exampleton was completed in 1895 with 3 bronze bells."
        )
        self.records: dict[str, dict[str, Any]] = {
            "rec-1": {
                "id": "rec-1",
                "site_id": "tiruvannamalai",
                "language": "en",
                "record_ref": "FIX-DOC-001",
                "version": 1,
                "label": "documented",
                "claim_text": "The fictional Clocktower of Exampleton was completed in 1895.",
                "claim_normalized": "the fictional clocktower of exampleton was completed in 1895",
                "aliases": ["Fictional clocktower of Exampleton was built in 1895"],
                "source_name": "Fictional Test Registry (TEST DATA ONLY)",
                "source_url": "https://example.invalid/records/fix-doc-001",
                "archive_ref": "TEST-ARCHIVE/FIX-DOC-001",
                "excerpt": excerpt,
                "licence": "CC0-1.0 (TEST DATA)",
                "reviewer": "test-auditor-fixture",
                "last_reviewed": "2026-01-15T00:00:00Z",
                "sha256": _sha(excerpt),
                "status": "reviewed",
                "is_fixture": True,
            }
        }
        self.history: dict[str, list[dict[str, Any]]] = {}
        self.scripts: dict[str, dict[str, Any]] = {}

    def ping(self) -> bool:
        return self.healthy

    def get_user_role(self, user_id: str) -> Optional[dict[str, Any]]:
        return self.roles.get(user_id)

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
        ids = []
        for r in accepted_rows:
            rid = str(uuid.uuid4())
            rec = dict(r)
            rec.update({"id": rid, "version": 1, "last_reviewed": None, "status": "draft"})
            self.records[rid] = rec
            self.history.setdefault(rid, []).append(
                {"action": "created", "actor_id": imported_by, "after_state": rec}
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
        rec["status"] = {"approve": "reviewed", "reject": "rejected", "supersede": "superseded"}[action]
        rec["reviewer"] = reviewer
        rec["reviewed_by"] = reviewed_by
        rec["last_reviewed"] = datetime.now(timezone.utc).isoformat()
        rec["review_note"] = note
        self.history.setdefault(record_id, []).append(
            {"action": rec["status"], "actor_id": reviewed_by, "note": note}
        )
        return dict(rec)

    def get_record_history(self, record_id: str):
        return list(self.history.get(record_id, []))

    def save_script_check(self, *, user_id, title, raw_script, result: ScriptCheckResult):
        sid = str(uuid.uuid4())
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
            "created_by": user_id,
            "approved_by": None,
            "approved_at": None,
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
            raise AppError(403, "FORBIDDEN", "Forbidden.")
        return s

    def update_script_claim(self, *, script_id, claim_id, user_id, is_auditor, rewrite_text, verdict_action):
        s = self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)
        for sent in s["sentences"]:
            for c in sent["claims"]:
                if c["id"] == claim_id:
                    if verdict_action is not None and c["match_method"] == "llm_entailment" and not is_auditor:
                        raise AppError(403, "FORBIDDEN", "Only auditors may approve LLM suggestions.")
                    if rewrite_text is not None:
                        c["rewrite_text"] = rewrite_text
                    if verdict_action == "approve":
                        c["verdict_status"] = "approved"
                    elif verdict_action == "reject":
                        c["verdict_status"] = "rejected"
                    sent["summary_label"] = sentence_summary([x["label"] for x in sent["claims"]])
                    return c
        raise AppError(404, "NOT_FOUND", "Claim not found.")

    def approve_script(self, *, script_id, user_id, is_auditor):
        s = self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)
        for sent in s["sentences"]:
            for c in sent["claims"]:
                if c["verdict_status"] == "suggested":
                    raise AppError(409, "UNRESOLVED_SUGGESTIONS", "Resolve LLM suggestions first.")
        s["status"] = "approved"
        s["approved_by"] = user_id
        s["approved_at"] = datetime.now(timezone.utc).isoformat()
        return s


def _make_settings(**overrides) -> Settings:
    base = Settings(
        app_env="test",
        cors_origins=("http://localhost:5173",),
        max_script_chars=500,
        max_csv_bytes=102400,
        max_csv_rows=50,
        rate_limit_per_minute=30,
        request_timeout_seconds=10.0,
        database_url="",
        supabase_url="",
        supabase_jwt_secret=TEST_JWT_SECRET,
        local_demo_mode=False,
        live_llm_enabled=False,
        live_search_enabled=False,
        llm_provider="",
        llm_model="",
        llm_api_key="",
        gemini_api_key="",
        tavily_api_key="",
        sarvam_api_key="",
        llm_base_url="",
        llm_timeout_seconds=5.0,
    )
    return replace(base, **overrides)


def test_health_and_readiness_endpoints():
    repo = FakeRepository(healthy=True)
    client = TestClient(create_app(_make_settings(), repo))
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert "X-Request-Id" in r.headers

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["manifest"]["ok"] is True

    unhealthy_client = TestClient(create_app(_make_settings(), FakeRepository(healthy=False)))
    assert unhealthy_client.get("/health/ready").status_code == 503


def test_auth_error_envelope_and_role_guards():
    client = TestClient(create_app(_make_settings(), FakeRepository()))
    # Missing bearer token
    r = client.get("/auth/me")
    assert r.status_code == 401
    body = r.json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert body["request_id"]

    guide_hdr = {"Authorization": f"Bearer {_make_token('guide-1', 'guide@example.invalid')}"}
    me = client.get("/auth/me", headers=guide_hdr)
    assert me.status_code == 200
    assert me.json()["role"] == "guide"

    # Guide cannot approve records or view history
    assert client.post("/records/rec-1/review", json={"action": "approve"}, headers=guide_hdr).status_code == 403
    assert client.get("/records/rec-1/history", headers=guide_hdr).status_code == 403


def test_check_script_edit_approve_and_export():
    client = TestClient(create_app(_make_settings(), FakeRepository()))
    guide_hdr = {"Authorization": f"Bearer {_make_token('guide-1', 'guide@example.invalid')}"}

    resp = client.post(
        "/guide/check-script",
        headers=guide_hdr,
        json={
            "site_id": "tiruvannamalai",
            "language": "en",
            "title": "Sample Fictional Walk",
            "script": "The fictional Clocktower of Exampleton was completed in 1895. Unknown fictional claim.",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["test_data"] is True
    assert data["sentences"][0]["claims"][0]["label"] == "documented"
    assert data["sentences"][1]["claims"][0]["label"] == "unverified"
    script_id = data["id"]

    # Cannot export before approval
    assert client.get(f"/guide/scripts/{script_id}/export", headers=guide_hdr).status_code == 409

    # Edit rewrite on unverified claim
    claim_id = data["sentences"][1]["claims"][0]["id"]
    upd = client.patch(
        f"/guide/scripts/{script_id}/claims/{claim_id}",
        headers=guide_hdr,
        json={"rewrite_text": "[Omitted pending archive check]"},
    )
    assert upd.status_code == 200
    assert upd.json()["rewrite_text"] == "[Omitted pending archive check]"

    # Approve and export markdown with TEST DATA banner
    assert client.post(f"/guide/scripts/{script_id}/approve", headers=guide_hdr).status_code == 200
    exp = client.get(f"/guide/scripts/{script_id}/export?format=markdown", headers=guide_hdr)
    assert exp.status_code == 200
    assert "TEST DATA" in exp.text
    assert "FIX-DOC-001" in exp.text


def test_input_limit_and_rate_limiting():
    client = TestClient(create_app(_make_settings(max_script_chars=20, rate_limit_per_minute=2), FakeRepository()))
    guide_hdr = {"Authorization": f"Bearer {_make_token('guide-1', 'guide@example.invalid')}"}

    too_big = client.post(
        "/guide/check-script",
        headers=guide_hdr,
        json={"script": "x" * 25},
    )
    assert too_big.status_code == 413
    assert too_big.json()["error"]["code"] == "SCRIPT_TOO_LARGE"

    # Second request passes (2/min), third is rate-limited
    assert client.get("/auth/me", headers=guide_hdr).status_code == 200
    rl = client.get("/auth/me", headers=guide_hdr)
    assert rl.status_code == 429
    assert rl.json()["error"]["code"] == "RATE_LIMITED"


def test_csv_import_manifest_verification_review_and_production_block():
    dev_client = TestClient(create_app(_make_settings(app_env="development"), FakeRepository()))
    aud_hdr = {"Authorization": f"Bearer {_make_token('auditor-1', 'auditor@example.invalid')}"}

    csv_bytes = FIXTURE_CSV.read_bytes()
    imp = dev_client.post(
        "/records/import?site_id=tiruvannamalai&language=en",
        headers=aud_hdr,
        files={"file": ("fictional_records.csv", csv_bytes, "text/csv")},
    )
    assert imp.status_code == 200
    body = imp.json()
    assert body["manifest_verified"] is True
    assert body["accepted_count"] == 5
    assert body["rejected_count"] == 0

    new_id = body["record_ids"][0]
    rev = dev_client.post(
        f"/records/{new_id}/review",
        headers=aud_hdr,
        json={"action": "approve", "note": "Fixture approved in test env."},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "reviewed"

    hist = dev_client.get(f"/records/{new_id}/history", headers=aud_hdr)
    assert hist.status_code == 200
    assert len(hist.json()["history"]) >= 2

    # In production, fixture CSV import is blocked
    prod_client = TestClient(create_app(_make_settings(app_env="production"), FakeRepository()))
    blocked = prod_client.post(
        "/records/import?site_id=tiruvannamalai&language=en",
        headers=aud_hdr,
        files={"file": ("fictional_records.csv", csv_bytes, "text/csv")},
    )
    assert blocked.status_code == 422
    assert any(e["field"] == "is_fixture" for e in blocked.json()["error"]["details"])


def test_csv_rejects_unsafe_url_and_missing_licence():
    client = TestClient(create_app(_make_settings(), FakeRepository()))
    aud_hdr = {"Authorization": f"Bearer {_make_token('auditor-1', 'auditor@example.invalid')}"}
    bad_csv = (
        "site_id,language,record_ref,label,claim_text,source_name,source_url,archive_ref,excerpt,licence,is_fixture\n"
        "tiruvannamalai,en,BAD-1,documented,Claim,Src,javascript:alert(1),,Excerpt,,true\n"
    ).encode("utf-8")
    resp = client.post(
        "/records/import?site_id=tiruvannamalai&language=en",
        headers=aud_hdr,
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert resp.status_code == 422
    fields = {e["field"] for e in resp.json()["error"]["details"]}
    assert "source_url" in fields
    assert "licence" in fields


def test_only_auditor_can_approve_llm_suggestion_and_unblocks_script_approval():
    repo = FakeRepository()
    script_id = "script-llm-1"
    claim_id = "claim-llm-1"
    repo.scripts[script_id] = {
        "id": script_id,
        "site_id": "tiruvannamalai",
        "language": "en",
        "title": "LLM Test",
        "raw_script": "The fictional Clocktower of Exampleton has 3 bronze bells.",
        "status": "draft",
        "has_fixture_evidence": True,
        "test_data": True,
        "created_by": "guide-1",
        "approved_by": None,
        "approved_at": None,
        "sentences": [
            {
                "sentence_index": 0,
                "sentence_text": "The fictional Clocktower of Exampleton has 3 bronze bells.",
                "summary_label": "documented",
                "claims": [
                    {
                        "id": claim_id,
                        "label": "documented",
                        "match_method": "llm_entailment",
                        "verdict_status": "suggested",
                        "citation": None,
                        "rewrite_text": "The fictional Clocktower of Exampleton has 3 bronze bells.",
                    }
                ],
            }
        ],
    }
    client = TestClient(create_app(_make_settings(), repo))
    guide_hdr = {"Authorization": f"Bearer {_make_token('guide-1', 'guide@example.invalid')}"}
    aud_hdr = {"Authorization": f"Bearer {_make_token('auditor-1', 'auditor@example.invalid')}"}

    # Script cannot be approved while LLM suggestion is unresolved
    assert client.post(f"/guide/scripts/{script_id}/approve", headers=guide_hdr).status_code == 409
    # Guide cannot approve LLM suggestion
    assert (
        client.patch(
            f"/guide/scripts/{script_id}/claims/{claim_id}",
            headers=guide_hdr,
            json={"verdict_action": "approve"},
        ).status_code
        == 403
    )
    # Auditor approves suggestion, then guide approves script
    assert (
        client.patch(
            f"/guide/scripts/{script_id}/claims/{claim_id}",
            headers=aud_hdr,
            json={"verdict_action": "approve"},
        ).status_code
        == 200
    )
    assert client.post(f"/guide/scripts/{script_id}/approve", headers=guide_hdr).status_code == 200


def test_local_demo_mode_blocked_in_production():
    with pytest.raises(RuntimeError, match="LOCAL_DEMO_MODE"):
        create_app(_make_settings(app_env="production", local_demo_mode=True))


def test_local_demo_mode_login_and_check_script():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    login = client.post("/auth/local-demo-login?role=guide")
    assert login.status_code == 200
    tok = login.json()["access_token"]
    assert login.json()["test_data"] is True
    res = client.post(
        "/guide/check-script",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "site_id": "tiruvannamalai",
            "language": "en",
            "script": "The fictional Clocktower of Exampleton was completed in 1895.",
        },
    )
    assert res.status_code == 200
    assert res.json()["sentences"][0]["claims"][0]["label"] == "documented"


def test_check_script_normalizes_site_and_language_case():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    tok = client.post("/auth/local-demo-login?role=guide").json()["access_token"]
    res = client.post(
        "/guide/check-script",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "site_id": " Tiruvannamalai ",
            "language": "EN",
            "script": "The fictional Clocktower of Exampleton was completed in 1895.",
        },
    )
    assert res.status_code == 200
    assert res.json()["site_id"] == "tiruvannamalai"
    assert res.json()["language"] == "en"
