"""Tests for public (no sign-in) visitor endpoints: /public/check and /public/sources."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.pipeline import REVIEW_NOTICE, SearchResult
from tests.test_api import _make_settings


class _StubSearch:
    def __init__(self, results: list[SearchResult], err: str | None = None) -> None:
        self.results = results
        self.err = err

    def search(self, query: str):
        return self.results, self.err


def test_public_sources_requires_no_auth_and_lists_seven_sources():
    client = TestClient(create_app(_make_settings()))
    r = client.get("/public/sources")
    assert r.status_code == 200
    assert len(r.json()["sources"]) == 7


def test_public_check_requires_no_auth_and_uses_simple_labels():
    app = create_app(_make_settings())
    passage = "It is said that a fictional stone lamp glows at dusk."
    app.state.search_adapter = _StubSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/lamp-demo",
                item_ref="lamp-demo",
                title="Lamp Demo",
                text=passage,
                domain="archives_history",
            )
        ]
    )
    app.state.llm_adapter = None
    client = TestClient(app)

    # Blank rejected
    assert client.post("/public/check", json={"query": "   "}).status_code == 422

    # Valid query needs NO Authorization header
    r = client.post(
        "/public/check",
        json={"query": "It is said that a fictional stone lamp glows at dusk."},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["review_notice"] == REVIEW_NOTICE
    c = body["sentences"][0]["claims"][0]
    assert c["display_label"] == "People's story"
    assert c["citation"]["item_ref"] == "lamp-demo"

    # Out-of-scope returns We don't know with explicit reason
    oos = client.post("/public/check", json={"query": "Is locker free of cost?"})
    assert oos.status_code == 200
    c_oos = oos.json()["sentences"][0]["claims"][0]
    assert c_oos["display_label"] == "We don't know"
    assert c_oos["reason"] == "out_of_scope"
