"""Tests for Phase 3 shareable visitor links (guide shares, visitor opens without sign-in)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.pipeline import REVIEW_NOTICE
from tests.test_api import _make_settings


def test_guide_creates_share_link_and_visitor_opens_without_signin():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    guide_tok = client.post("/auth/local-demo-login?role=guide").json()["access_token"]
    guide_hdr = {"Authorization": f"Bearer {guide_tok}"}

    # Guide checks script
    chk = client.post(
        "/guide/check-script",
        headers=guide_hdr,
        json={
            "site_id": "tiruvannamalai",
            "language": "en",
            "title": "Fictional Walk",
            "script": "King Varma built this temple in 1010. A sleeping elephant showed him where to build it. The tower is the tallest in the region.",
        },
    )
    assert chk.status_code == 200
    script_id = chk.json()["id"]

    # Unauthenticated cannot create a share link
    assert client.post(f"/guide/scripts/{script_id}/share").status_code == 401

    # Guide creates share link
    share = client.post(f"/guide/scripts/{script_id}/share", headers=guide_hdr)
    assert share.status_code == 200
    token = share.json()["share_token"]
    assert share.json()["share_path"] == f"/?share={token}"

    # Visitor opens WITHOUT sign-in
    pub = client.get(f"/public/scripts/{token}")
    assert pub.status_code == 200
    body = pub.json()
    assert body["title"] == "Fictional Walk"
    assert body["test_data"] is True
    assert body["review_notice"] == REVIEW_NOTICE
    labels = [s["claims"][0]["display_label"] for s in body["sentences"]]
    assert labels == ["Records say different", "People's story", "We don't know"]

    # Invalid token returns 404
    assert client.get("/public/scripts/nonexistent-token-xyz").status_code == 404
