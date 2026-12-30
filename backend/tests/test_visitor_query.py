"""Tests for secondary flow: POST /visitor/query reusing the same verdict engine."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_api import _make_settings


def test_visitor_query_uses_same_verdict_engine_and_auth():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    # Unauthenticated rejected
    assert client.post("/visitor/query", json={"query": "hello"}).status_code == 401

    tok = client.post("/auth/local-demo-login?role=guide").json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    # Blank query rejected
    assert client.post("/visitor/query", headers=hdr, json={"query": "   "}).status_code == 422

    # Site defaults to tiruvannamalai (optional location)
    res = client.post(
        "/visitor/query",
        headers=hdr,
        json={"query": "The fictional Clocktower of Exampleton was completed in 1895."},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["site_id"] == "tiruvannamalai"
    claim = body["sentences"][0]["claims"][0]
    assert claim["label"] == "documented"
    assert claim["citation"]["record_ref"] == "FIX-DOC-001"
    assert claim["citation"]["domain"] == "archives_history"
    assert body["follow_up_suggestions"]

    # Out-of-scope logistics flagged clearly
    oos = client.post(
        "/visitor/query",
        headers=hdr,
        json={"query": "Keeping luggage in locker is not free of cost."},
    )
    assert oos.status_code == 200
    c_oos = oos.json()["sentences"][0]["claims"][0]
    assert c_oos["out_of_scope"] is True
    assert c_oos["label"] == "unverified"
    assert "heritage sites, history, and local tradition only" in c_oos["domain_reason"]
