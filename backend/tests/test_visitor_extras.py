"""Tests for Phase 4 visitor extras: 3 neutral follow-up questions & ephemeral Near me."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.pipeline import SearchResult
from app.pipeline.extras import suggest_follow_up_questions
from tests.test_api import _make_settings


class _StubSearch:
    def search(self, query: str):
        return [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/demo-1",
                item_ref="demo-1",
                title="Demo",
                text="Fictional gazetteer entry.",
                domain="archives_history",
            )
        ], None


def test_follow_ups_always_three_neutral_questions():
    for domain in ("inscriptions_archaeology", "archives_history", "mythology_oral_tradition"):
        for lbl in ("documented", "local_tradition", "conflicts_with_record", "unverified"):
            qs = suggest_follow_up_questions(domain, lbl)
            assert len(qs) == 3
            assert all(q.endswith("?") for q in qs)
            assert all("fake" not in q.lower() for q in qs)

    scoped = suggest_follow_up_questions(
        "inscriptions_archaeology",
        "documented",
        "Hampi was the capital of the Vijayanagara Empire.",
    )
    assert len(scoped) == 3
    assert all("Hampi" in q for q in scoped)


def test_public_check_returns_three_follow_ups():
    app = create_app(_make_settings())
    app.state.search_adapter = _StubSearch()
    app.state.llm_adapter = None
    client = TestClient(app)
    r = client.post("/public/check", json={"query": "An inscription dates this tower to 1895."})
    assert r.status_code == 200
    assert len(r.json()["follow_up_questions"]) == 3


def test_near_me_matches_pilot_site_and_does_not_store_coordinates():
    app = create_app(_make_settings())
    client = TestClient(app)

    # Near Tiruvannamalai
    near = client.post("/public/near-me", json={"lat": 12.23, "lon": 79.07})
    assert near.status_code == 200
    assert near.json()["matched"] is True
    assert near.json()["suggested_site"]["site_id"] == "tiruvannamalai"
    assert len(near.json()["suggested_site"]["suggested_questions"]) == 3

    # Near Tirumala / Tirupati
    tiru = client.post("/public/near-me", json={"lat": 13.68, "lon": 79.35})
    assert tiru.status_code == 200
    assert tiru.json()["matched"] is True
    assert tiru.json()["suggested_site"]["site_id"] == "tirumala"
    assert "Tirumala" in tiru.json()["suggested_site"]["name"]

    # Far away
    far = client.post("/public/near-me", json={"lat": 51.5074, "lon": -0.1278})
    assert far.status_code == 200
    assert far.json()["matched"] is False

    # Invalid coordinates rejected
    assert client.post("/public/near-me", json={"lat": 120.0, "lon": 0.0}).status_code == 422

    # Coordinates not stored on app state cache
    assert len(app.state.pipeline_cache._store) == 0
