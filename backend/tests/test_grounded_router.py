"""Tests for automatic domain routing and grounded search verification (Option A)."""
from __future__ import annotations

import hashlib
import json

import httpx
from fastapi.testclient import TestClient

from app.domain_router import classify_domain
from app.grounded_verify import build_site_query, verify_claim_with_grounding
from app.main import create_app
from tests.test_api import _make_settings


def _gemini_response(payload: dict, grounding_uris: list[dict[str, str]]) -> dict:
    return {
        "candidates": [
            {
                "content": {"parts": [{"text": json.dumps(payload)}]},
                "groundingMetadata": {
                    "groundingChunks": [{"web": g} for g in grounding_uris]
                },
            }
        ]
    }


def test_domain_router_classifies_all_three_domains_and_out_of_scope():
    assert classify_domain("The temple gopuram pillar inscription was carved in 1350.").domain == "inscriptions_archaeology"
    assert classify_domain("The district gazetteer archival record opened in 1904.").domain == "archives_history"
    assert classify_domain("A folklore legend says a sacred golden bell chimes in rain.").domain == "mythology_oral_tradition"
    oos = classify_domain("Keeping luggage in locker is not free of cost in tirumala")
    assert oos.out_of_scope is True


def test_build_site_query_restricts_to_domain_hosts():
    q = build_site_query("test monument inscription", "inscriptions_archaeology")
    assert "site:bharatshri.asi.gov.in" in q
    assert "site:whc.unesco.org" in q
    assert "site:sacred-texts.com" not in q


def test_grounded_verify_accepts_grounded_allowlisted_source():
    excerpt = "The monument inscription was carved in 1350."
    url = "https://whc.unesco.org/en/list/1234/"
    settings = _make_settings(
        live_search_enabled=True,
        llm_provider="gemini",
        llm_model="gemini-2.5-flash",
        gemini_api_key="fake-test-key",
    )

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_gemini_response(
                {
                    "label": "documented",
                    "source_name": "UNESCO World Heritage Centre",
                    "source_url": url,
                    "record_ref": "UNESCO-1234",
                    "excerpt": excerpt,
                },
                [{"uri": url, "title": "UNESCO"}],
            ),
        )

    res = verify_claim_with_grounding(
        "The monument inscription was carved in 1350.",
        "inscriptions_archaeology",
        settings,
        transport=httpx.MockTransport(handler),
    )
    assert res is not None
    assert res["label"] == "documented"
    assert res["match_method"] == "grounded_search"
    assert res["verdict_status"] == "suggested"
    assert res["citation"]["domain"] == "inscriptions_archaeology"
    assert res["citation"]["source_url"] == url
    assert res["citation"]["sha256"] == hashlib.sha256(excerpt.encode("utf-8")).hexdigest()


def test_grounded_verify_rejects_ungrounded_and_non_allowlisted_urls():
    settings = _make_settings(
        live_search_enabled=True,
        llm_provider="gemini",
        gemini_api_key="fake-test-key",
    )

    # URL returned by model is NOT inside groundingChunks -> rejected
    def ungrounded(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_gemini_response(
                {
                    "label": "documented",
                    "source_name": "Fake",
                    "source_url": "https://whc.unesco.org/fake/",
                    "excerpt": "Made up.",
                },
                [{"uri": "https://whc.unesco.org/real/", "title": "UNESCO"}],
            ),
        )

    assert (
        verify_claim_with_grounding(
            "Some inscription.", "inscriptions_archaeology", settings, transport=httpx.MockTransport(ungrounded)
        )
        is None
    )

    # Random blog even if present in groundingChunks -> rejected
    def random_blog(req: httpx.Request) -> httpx.Response:
        blog = "https://random-blog.example/post"
        return httpx.Response(
            200,
            json=_gemini_response(
                {"label": "documented", "source_name": "Blog", "source_url": blog, "excerpt": "Text."},
                [{"uri": blog, "title": "Blog"}],
            ),
        )

    assert (
        verify_claim_with_grounding(
            "Some inscription.", "inscriptions_archaeology", settings, transport=httpx.MockTransport(random_blog)
        )
        is None
    )


def test_grounded_verify_blocks_mythology_documented_and_date_mismatch():
    settings = _make_settings(
        live_search_enabled=True,
        llm_provider="gemini",
        gemini_api_key="fake-test-key",
    )

    # Mythology claim where model tries to say "documented" -> downgraded to local_tradition
    def myth_handler(req: httpx.Request) -> httpx.Response:
        url = "https://sacred-texts.com/hin/sample.htm"
        return httpx.Response(
            200,
            json=_gemini_response(
                {
                    "label": "documented",
                    "source_name": "Internet Sacred Text Archive",
                    "source_url": url,
                    "excerpt": "A folklore legend speaks of a golden bell.",
                },
                [{"uri": url, "title": "Sacred Texts"}],
            ),
        )

    myth_res = verify_claim_with_grounding(
        "A folklore legend speaks of a golden bell.",
        "mythology_oral_tradition",
        settings,
        transport=httpx.MockTransport(myth_handler),
    )
    assert myth_res is not None
    assert myth_res["label"] == "local_tradition"
    assert myth_res["label"] != "documented"

    # Rule 3 date mismatch blocks documented
    def mismatch_handler(req: httpx.Request) -> httpx.Response:
        url = "https://whc.unesco.org/en/list/999/"
        return httpx.Response(
            200,
            json=_gemini_response(
                {
                    "label": "documented",
                    "source_name": "UNESCO",
                    "source_url": url,
                    "excerpt": "The tower inscription was carved in 1350.",
                },
                [{"uri": url, "title": "UNESCO"}],
            ),
        )

    mm_res = verify_claim_with_grounding(
        "The tower inscription was carved in 1899.",
        "inscriptions_archaeology",
        settings,
        transport=httpx.MockTransport(mismatch_handler),
    )
    assert mm_res is not None
    assert mm_res["label"] == "unverified"
    assert mm_res["match_method"] == "mismatch"


def test_check_script_attaches_detected_domain_and_out_of_scope():
    client = TestClient(create_app(_make_settings(app_env="development", local_demo_mode=True)))
    tok = client.post("/auth/local-demo-login?role=guide").json()["access_token"]
    r = client.post(
        "/guide/check-script",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "site_id": "tiruvannamalai",
            "language": "en",
            "script": "The temple inscription was carved in 1350. Keeping luggage in locker is not free of cost.",
        },
    )
    assert r.status_code == 200
    s0 = r.json()["sentences"][0]["claims"][0]
    s1 = r.json()["sentences"][1]["claims"][0]
    assert s0["detected_domain"] == "inscriptions_archaeology"
    assert s0["out_of_scope"] is False
    assert "site:bharatshri.asi.gov.in" in s0["site_search_query"]
    assert s1["out_of_scope"] is True
