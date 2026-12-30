"""Tests for Source Rules: sources table, candidate/approved gate, domain rules, no runtime scraping."""
from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from app.config import MANIFEST_PATH
from app.csv_import import validate_records_csv
from app.domains import load_domains_registry, validate_archive_org_item_url
from app.engine.models import RecordInput
from app.engine.verdict import check_script
from app.main import create_app
from tests.test_api import _make_settings, _make_token


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rec(**overrides) -> RecordInput:
    excerpt = overrides.pop(
        "excerpt",
        "TEST DATA: Fictional ledger record completed in 1895.",
    )
    base = dict(
        id="r1",
        site_id="tiruvannamalai",
        language="en",
        record_ref="FIX-S-001",
        version=1,
        label="documented",
        claim_text="The fictional Clocktower of Exampleton was completed in 1895.",
        aliases=(),
        source_name="Fictional Test Registry (TEST DATA ONLY)",
        source_url="https://example.invalid/r1",
        archive_ref="TEST/1",
        excerpt=excerpt,
        licence="CC0-1.0",
        reviewer="test-auditor",
        last_reviewed="2026-01-15T00:00:00Z",
        sha256=_sha(excerpt),
        status="reviewed",
        is_fixture=True,
        domain="archives_history",
        source_status="approved",
    )
    base.update(overrides)
    return RecordInput(**base)


def test_domains_registry_contains_three_domains_and_nine_sources():
    reg = load_domains_registry()
    domains = reg["domains"]
    assert [d["id"] for d in domains] == [
        "inscriptions_archaeology",
        "archives_history",
        "mythology_oral_tradition",
    ]
    assert all(len(d["sources"]) == 3 for d in domains)


def test_candidate_source_cannot_support_a_label():
    rec = _rec(source_status="candidate")
    res = check_script(
        rec.claim_text,
        records=[rec],
        site_id="tiruvannamalai",
        language="en",
        allow_fixtures=True,
    )
    claim = res.sentences[0].claims[0]
    assert claim.label == "unverified"
    assert claim.citation is None


def test_citation_requires_valid_domain():
    rec_bad = _rec(domain="")
    res_bad = check_script(
        rec_bad.claim_text,
        records=[rec_bad],
        site_id="tiruvannamalai",
        language="en",
        allow_fixtures=True,
    )
    assert res_bad.sentences[0].claims[0].label == "unverified"

    rec_ok = _rec(domain="inscriptions_archaeology")
    res_ok = check_script(
        rec_ok.claim_text,
        records=[rec_ok],
        site_id="tiruvannamalai",
        language="en",
        allow_fixtures=True,
    )
    assert res_ok.sentences[0].claims[0].citation["domain"] == "inscriptions_archaeology"


def test_mythology_oral_tradition_never_supports_documented():
    # Blocked in verdict engine
    rec = _rec(domain="mythology_oral_tradition", label="documented")
    res = check_script(
        rec.claim_text,
        records=[rec],
        site_id="tiruvannamalai",
        language="en",
        allow_fixtures=True,
    )
    assert res.sentences[0].claims[0].label == "unverified"

    # Allowed for local_tradition
    rec_trad = _rec(domain="mythology_oral_tradition", label="local_tradition")
    res_trad = check_script(
        rec_trad.claim_text,
        records=[rec_trad],
        site_id="tiruvannamalai",
        language="en",
        allow_fixtures=True,
    )
    assert res_trad.sentences[0].claims[0].label == "local_tradition"
    assert res_trad.sentences[0].claims[0].citation["domain"] == "mythology_oral_tradition"

    # Blocked in CSV import
    bad_csv = (
        "site_id,language,record_ref,label,claim_text,source_name,source_url,excerpt,licence,domain,is_fixture\n"
        "tiruvannamalai,en,M-1,documented,Claim,IGNCA,https://ignca.gov.in/archives/item1,Ex,CC0,mythology_oral_tradition,true\n"
    ).encode("utf-8")
    csv_res = validate_records_csv(
        bad_csv,
        filename="bad.csv",
        max_bytes=102400,
        max_rows=50,
        allow_fixtures=True,
        manifest_path=MANIFEST_PATH,
    )
    assert len(csv_res.accepted_rows) == 0
    assert any(e["field"] == "label" for e in csv_res.errors)


def test_archive_org_requires_item_level_url():
    assert validate_archive_org_item_url("https://archive.org/") is not None
    assert validate_archive_org_item_url("https://archive.org/search?query=foo") is not None
    assert validate_archive_org_item_url("https://archive.org/details/example-item-001") is None


def test_sources_api_all_start_candidate_auditor_only_and_no_runtime_lookup():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    guide_tok = client.post("/auth/local-demo-login?role=guide").json()["access_token"]
    aud_tok = client.post("/auth/local-demo-login?role=auditor").json()["access_token"]
    guide_hdr = {"Authorization": f"Bearer {guide_tok}"}
    aud_hdr = {"Authorization": f"Bearer {aud_tok}"}

    # Runtime scraping endpoint must NOT exist.
    assert (
        client.post("/sources/lookup", headers=guide_hdr, json={"query": "test"}).status_code
        == 404
    )

    # All 9 real sources start as candidate.
    listing = client.get("/sources", headers=guide_hdr)
    assert listing.status_code == 200
    real_sources = [s for s in listing.json()["sources"] if not s.get("is_fixture")]
    assert len(real_sources) == 9
    assert all(s["status"] == "candidate" for s in real_sources)

    first_id = real_sources[0]["id"]
    # Guide cannot approve a source.
    assert (
        client.post(
            f"/sources/{first_id}/review",
            headers=guide_hdr,
            json={"status": "approved"},
        ).status_code
        == 403
    )
    # Auditor approves source.
    ok = client.post(
        f"/sources/{first_id}/review",
        headers=aud_hdr,
        json={"status": "approved"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
