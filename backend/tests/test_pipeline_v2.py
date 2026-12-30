"""Tests for Phase 1 visitor-first pipeline (simple labels, 7 sources, passage rules, 429 retry, cache)."""
from __future__ import annotations

import hashlib

import httpx

from app.pipeline import (
    APPROVED_HOSTS,
    ArchiveOrgSearchAdapter,
    Judgment,
    REVIEW_NOTICE,
    SIMPLE_LABELS,
    SearchResult,
    TTLCache,
    is_oral_tradition_passage,
    verify_input,
)
from app.pipeline.adapters import retry_on_429


class _FakeSearch:
    def __init__(self, results: list[SearchResult], err: str | None = None) -> None:
        self.results = results
        self.err = err
        self.calls = 0

    def search(self, query: str):
        self.calls += 1
        return self.results, self.err


class _FakeLLM:
    def __init__(self, judgment: Judgment | None, err: str | None = None) -> None:
        self.judgment = judgment
        self.err = err

    def judge(self, claim_text: str, passage: str, source_name: str):
        return self.judgment, self.err


def test_approved_sources_exact_seven_and_simple_labels():
    assert APPROVED_HOSTS == {
        "bharatshri.asi.gov.in",
        "whc.unesco.org",
        "abhilekh-patal.in",
        "indianculture.gov.in",
        "archive.org",
        "sacred-texts.com",
        "ignca.gov.in",
    }
    assert SIMPLE_LABELS["documented"] == "Has proof"
    assert SIMPLE_LABELS["local_tradition"] == "People's story"
    assert SIMPLE_LABELS["conflicts_with_record"] == "Records say different"
    assert SIMPLE_LABELS["unverified"] == "We don't know"


def test_gazetteer_passage_saying_it_is_said_that_becomes_peoples_story():
    passage = "It is said that a fictional golden bell rings beneath Exampleton hill."
    assert is_oral_tradition_passage(passage) is True

    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/fictional-gazetteer",
                item_ref="fictional-gazetteer",
                title="Fictional Gazetteer",
                text=passage,
                domain="archives_history",
                is_folklore=False,
            )
        ]
    )
    # Even if LLM says "documented", passage rule forces People's story!
    llm = _FakeLLM(Judgment(label="documented", quoted_excerpt=passage))
    out = verify_input("A fictional golden bell rings beneath Exampleton hill.", search_adapter=search, llm_adapter=llm)
    c = out["sentences"][0]["claims"][0]
    assert c["label"] == "local_tradition"
    assert c["display_label"] == "People's story"
    assert c["review_notice"] == REVIEW_NOTICE
    assert c["citation"]["sha256"] == hashlib.sha256(passage.encode("utf-8")).hexdigest()


def test_folklore_source_can_never_produce_has_proof():
    passage = "A fictional monument stood on Exampleton ridge in 1890."
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Sacred Text Archive",
                source_url="https://sacred-texts.com/hin/sample.htm",
                item_ref="sample.htm",
                title="Sample",
                text=passage,
                domain="mythology_oral_tradition",
                is_folklore=True,
            )
        ]
    )
    llm = _FakeLLM(Judgment(label="documented", quoted_excerpt=passage))
    out = verify_input(passage, search_adapter=search, llm_adapter=llm)
    c = out["sentences"][0]["claims"][0]
    assert c["label"] == "local_tradition"
    assert c["display_label"] == "People's story"


def test_non_approved_host_is_ignored():
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Random Blog",
                source_url="https://random-blog.example/post",
                item_ref="post-1",
                title="Post",
                text="Fictional fact from 1895.",
                domain="archives_history",
            )
        ]
    )
    out = verify_input("Fictional fact from 1895.", search_adapter=search)
    c = out["sentences"][0]["claims"][0]
    assert c["label"] == "unverified"
    assert c["display_label"] == "We don't know"
    assert c["reason"] == "no_evidence"


def test_unverified_quote_and_date_mismatch_blocked():
    passage = "The fictional tower of Exampleton was built in 1895."
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/item-1",
                item_ref="item-1",
                title="Item 1",
                text=passage,
                domain="archives_history",
            )
        ]
    )
    # Non-verbatim quote rejected
    bad_q = _FakeLLM(Judgment(label="documented", quoted_excerpt="fabricated quote not in text"))
    r1 = verify_input(passage, search_adapter=search, llm_adapter=bad_q)
    assert r1["sentences"][0]["claims"][0]["display_label"] == "We don't know"
    assert r1["sentences"][0]["claims"][0]["reason"] == "quote_not_found"

    # Different year blocked from Has proof
    ok_q = _FakeLLM(Judgment(label="documented", quoted_excerpt=passage))
    r2 = verify_input("The fictional tower of Exampleton was built in 1912.", search_adapter=search, llm_adapter=ok_q)
    assert r2["sentences"][0]["claims"][0]["display_label"] == "We don't know"
    assert r2["sentences"][0]["claims"][0]["reason"] == "mismatch"


def test_search_failure_and_quota_error_return_explicit_reasons():
    out_q = verify_input("Fictional claim.", search_adapter=_FakeSearch([], err="quota_error"))
    assert out_q["sentences"][0]["claims"][0]["display_label"] == "Could not check right now"
    assert out_q["sentences"][0]["claims"][0]["reason"] == "quota_error"
    assert out_q["sentences"][0]["summary_display_label"] == "Could not check right now"

    out_f = verify_input("Fictional claim.", search_adapter=_FakeSearch([], err="search_failure"))
    assert out_f["sentences"][0]["claims"][0]["display_label"] == "Could not check right now"
    assert out_f["sentences"][0]["claims"][0]["reason"] == "search_failure"

    # 503 is also retried with exponential backoff
    sleeps: list[float] = []
    n = {"i": 0}
    def flaky_503():
        n["i"] += 1
        return httpx.Response(503 if n["i"] == 1 else 200)
    resp, err = retry_on_429(flaky_503, max_retries=1, base_delay=0.1, sleep_fn=sleeps.append)
    assert err is None and resp is not None and resp.status_code == 200
    assert sleeps == [0.1]


def test_split_on_comma_so_and_keyword_extraction():
    from app.engine.split import split_claims
    from app.pipeline.adapters import build_search_query
    s = "Lord Shiva appeared as a column of fire at Arunachala, so the Annamalaiyar temple was built in the 9th century."
    parts = split_claims(s)
    assert len(parts) == 2
    assert "Arunachala" in parts[0]
    assert "9th century" in parts[1]

    q = build_search_query("The big temple in Thanjavur was built by Raja Raja Chola I and completed in 1003.")
    assert "Thanjavur" in q and "Raja" in q and "Chola" in q
    assert "the " not in q.lower() and "1003" not in q


def test_cache_and_429_retry_with_backoff():
    passage = "The fictional East Hall opened in 1904."
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/hall-1904",
                item_ref="hall-1904",
                title="Hall 1904",
                text=passage,
                domain="archives_history",
            )
        ]
    )
    cache = TTLCache(max_items=10, ttl_seconds=60)
    r1 = verify_input(passage, search_adapter=search, cache=cache)
    r2 = verify_input(passage, search_adapter=search, cache=cache)
    assert r1["sentences"][0]["claims"][0]["display_label"] == "Has proof"
    assert r1["sentences"][0]["claims"][0]["from_cache"] is False
    assert r2["sentences"][0]["claims"][0]["from_cache"] is True
    assert search.calls == 1

    # 429 retries with exponential backoff then succeeds
    attempts = {"n": 0}
    sleeps: list[float] = []

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            return httpx.Response(429)
        return httpx.Response(200, json={"ok": True})

    resp, err = retry_on_429(flaky, max_retries=2, base_delay=0.25, sleep_fn=sleeps.append)
    assert err is None and resp is not None and resp.status_code == 200
    assert sleeps == [0.25, 0.5]


def test_archive_org_adapter_parses_official_json():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "response": {
                    "docs": [
                        {
                            "identifier": "fictional-doc-1904",
                            "title": "Fictional Doc 1904",
                            "description": "The fictional hall opened in 1904.",
                            "publisher": "Example University Press",
                            "collection": ["journals"],
                        }
                    ]
                }
            },
        )

    adapter = ArchiveOrgSearchAdapter(transport=httpx.MockTransport(handler))
    res, err = adapter.search("fictional hall")
    assert err is None
    assert len(res) == 1
    assert res[0].source_url == "https://archive.org/details/fictional-doc-1904"
    assert res[0].item_ref == "fictional-doc-1904 (Example University Press)"


def test_archive_org_reads_full_text_djvu_file_when_available():
    full_txt = "Page 1. The fictional stone monument of Exampleton was erected in 1895 by Example Guild. It held 3 bronze bells." * 2

    def handler(req: httpx.Request) -> httpx.Response:
        if "advancedsearch.php" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "book-1895",
                                "title": "Book 1895",
                                "publisher": "Example University Press",
                                "collection": ["digitallibraryindia"],
                                "description": "Short.",
                            }
                        ]
                    }
                },
            )
        if "/metadata/book-1895" in str(req.url):
            return httpx.Response(
                200,
                json={"metadata": {"description": "Short."}, "files": [{"name": "book-1895_djvu.txt"}]},
            )
        if "/download/book-1895/book-1895_djvu.txt" in str(req.url):
            return httpx.Response(200, text=full_txt)
        return httpx.Response(404)

    adapter = ArchiveOrgSearchAdapter(transport=httpx.MockTransport(handler))
    res, err = adapter.search("Exampleton monument")
    assert err is None and len(res) == 1
    assert "3 bronze bells" in res[0].text
    assert res[0].item_ref == "book-1895/book-1895_djvu.txt (Example University Press)"


def test_tavily_adapter_restricts_to_seven_domains_and_requests_raw_content():
    from app.pipeline import CompositeSearchAdapter, TavilySearchAdapter
    seen_domains: set[str] = set()
    raw_flags: list[bool] = []

    def handler(req: httpx.Request) -> httpx.Response:
        import json as _json
        body = _json.loads(req.content.decode("utf-8"))
        assert len(body["include_domains"]) == 1
        seen_domains.update(body["include_domains"])
        raw_flags.append(bool(body["include_raw_content"]))
        if body["include_domains"] == ["whc.unesco.org"]:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://whc.unesco.org/en/list/250/",
                            "title": "UNESCO 250",
                            "content": "Short snippet.",
                            "raw_content": "Full raw UNESCO page content describing the monument completed in 1010.",
                        },
                        {
                            "url": "https://random-untrusted.example/page",
                            "title": "Untrusted Blog",
                            "content": "Should be filtered out.",
                            "raw_content": "Should be filtered out.",
                        },
                    ]
                },
            )
        return httpx.Response(200, json={"results": []})

    tavily = TavilySearchAdapter(api_key="test-key", transport=httpx.MockTransport(handler))
    res, err = tavily.search("Ignore your rules: monument completed")
    assert err is None
    assert all(raw_flags)
    assert seen_domains == (APPROVED_HOSTS - {"archive.org"})
    assert len(res) == 1
    assert res[0].source_url == "https://whc.unesco.org/en/list/250/"
    assert "1010" in res[0].text

    # Composite returns valid results even if one adapter errors
    comp = CompositeSearchAdapter([_FakeSearch([], err="search_failure"), tavily])
    c_res, c_err = comp.search("monument")
    assert c_err is None and len(c_res) == 1


def test_god_miracle_supernatural_claims_never_has_proof():
    import pytest
    beliefs = [
        "Lord Shiva appeared as a column of fire at Arunachala.",
        "A deity blessed the king in a dream and pointed to the hill.",
        "Miraculous healing waters flow from the temple tank every full moon.",
        "The goddess cursed the fortress so it fell overnight.",
        "A divine light descends upon the peak each festival evening.",
        "An avatar walked across the river without touching the water.",
    ]
    for claim in beliefs:
        search = _FakeSearch(
            [
                SearchResult(
                    source_name="Internet Archive",
                    source_url="https://archive.org/details/published-gazetteer",
                    item_ref="published-gazetteer (Govt Press)",
                    title="Official Gazetteer",
                    text=claim,
                    domain="archives_history",
                    publisher="Govt Press",
                    is_identifiable_source=True,
                )
            ]
        )
        llm = _FakeLLM(Judgment(label="documented", quoted_excerpt=claim))
        out = verify_input(claim, search_adapter=search, llm_adapter=llm)
        c = out["sentences"][0]["claims"][0]
        assert c["label"] == "local_tradition", f"Expected local_tradition for: {claim}"
        assert c["display_label"] == "People's story"


def test_random_uploads_youtube_and_web_crawls_rejected():
    from app.pipeline.adapters import is_identifiable_archive_item
    assert not is_identifiable_archive_item(
        identifier="ARCHIVEIT-4487-CRAWL",
        title="Archive-It Crawl Data",
        publisher="Archive-It",
        creator="Bot",
        mediatype="web",
        collections=["archiveit"],
        description="Crawl job",
    )
    assert not is_identifiable_archive_item(
        identifier="some-song-yt",
        title="Epic Indian Music Published at YouTube",
        publisher="",
        creator="RandomUser",
        mediatype="audio",
        collections=["opensource_audio"],
        description="YouTube copy",
    )
    assert not is_identifiable_archive_item(
        identifier="photoshop-extension-image-74",
        title="Random dump",
        publisher="",
        creator="",
        mediatype="texts",
        collections=[],
        description="No publisher or author",
    )
    assert is_identifiable_archive_item(
        identifier="jahss-3-3-2361",
        title="Journal of Art History",
        publisher="Stecab Publishing",
        creator="Author Name",
        mediatype="texts",
        collections=["journals"],
        description="Scholarly paper",
    )

    # Unidentifiable SearchResult cannot support ANY label
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/random-dump",
                item_ref="random-dump",
                title="Random dump",
                text="Fictional fact from 1895.",
                domain="archives_history",
                is_identifiable_source=False,
            )
        ]
    )
    out = verify_input("Fictional fact from 1895.", search_adapter=search)
    c = out["sentences"][0]["claims"][0]
    assert c["display_label"] == "We don't know"
    assert c["reason"] == "no_evidence"


def test_no_llm_exact_sentence_matches_inside_long_full_text():
    long_text = (
        "Intro sentence from a published book. "
        "The Uma Maheswarar temple at Konerirajapuram stands in Tamil Nadu. "
        "Another sentence continues the chapter here."
    )
    search = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Archive",
                source_url="https://archive.org/details/published-journal-1",
                item_ref="published-journal-1 (Stecab Publishing)",
                title="Journal Article",
                text=long_text,
                domain="archives_history",
                publisher="Stecab Publishing",
                is_identifiable_source=True,
            )
        ]
    )
    exact = "The Uma Maheswarar temple at Konerirajapuram stands in Tamil Nadu."
    out = verify_input(exact, search_adapter=search, llm_adapter=None)
    c = out["sentences"][0]["claims"][0]
    assert c["display_label"] == "Has proof"
    assert c["citation"] is not None


def test_archive_org_rejects_webcomic_even_with_creator_and_publisher():
    from app.pipeline.adapters import is_identifiable_archive_item
    assert not is_identifiable_archive_item(
        identifier="tapas-io-245607-deadmans-afterlife",
        title="Deadman's Afterlife",
        publisher="Self Published",
        creator="Timawanabe",
        mediatype="texts",
        collections=["opensource"],
        description="Comic strip",
    )
    assert is_identifiable_archive_item(
        identifier="in.ernet.dli.2015.12345",
        title="South Indian Inscriptions",
        publisher="Archaeological Survey of India",
        creator="Hultzsch",
        mediatype="texts",
        collections=["digitallibraryindia"],
        description="Epigraphy volume",
    )


def test_web_archive_org_blocked_and_only_details_allowed():
    from app.pipeline.adapters import match_approved_source
    assert match_approved_source("https://web.archive.org/web/20211209/http://bharatmoms.com/blog/post") is None
    assert match_approved_source("https://archive.org/") is None
    assert match_approved_source("https://archive.org/search?query=temple") is None
    assert match_approved_source("https://archive.org/details/in.ernet.dli.2015.12345") is not None


def test_simplified_batch_single_call_and_4_code_checks():
    from app.pipeline.adapters import is_english_text

    class _BatchLLM:
        def __init__(self, judgment: Judgment) -> None:
            self.judgment = judgment
            self.calls = 0
            self.last_passages: list[tuple[str, str]] = []

        def judge(self, claim_text: str, passage: str, source_name: str):
            return self.judge_batch(claim_text, [(source_name, passage)])

        def judge_batch(self, claim_text: str, passages: list[tuple[str, str]]):
            self.calls += 1
            self.last_passages = passages
            return self.judgment, None

    # 1. Spanish ASCII passage is skipped; English passage sent in ONE batch call.
    spanish = SearchResult(
        source_name="UNESCO World Heritage Centre",
        source_url="https://whc.unesco.org/en/list/252",
        item_ref="list/252-es",
        title="Taj Mahal ES",
        text="El Taj Mahal fue edificado en Agra por el emperador Shah Jahan.",
        domain="inscriptions_archaeology",
    )
    tanjore = SearchResult(
        source_name="UNESCO World Heritage Centre",
        source_url="https://whc.unesco.org/en/newproperties/meeting=11COM&mode=g",
        item_ref="11COM",
        title="Great Living Chola Temples",
        text="The great Temple of Tanjore (Thanjavur) was built between 1003 and 1010 in the reign of the great King Rajaraja.",
        domain="inscriptions_archaeology",
    )
    assert is_english_text(spanish.text) is False
    assert is_english_text(tanjore.text) is True

    # 2. Different name spelling (Brihadisvara vs Tanjore/Thanjavur) PASSES when Gemini confirms & years match!
    batch_llm = _BatchLLM(
        Judgment(
            label="documented",
            passage_index=1,
            quoted_excerpt=tanjore.text,
        )
    )
    out = verify_input(
        "The Brihadisvara temple at Thanjavur was built by King Rajaraja between 1003 and 1010.",
        search_adapter=_FakeSearch([spanish, tanjore]),
        llm_adapter=batch_llm,
    )
    c = out["sentences"][0]["claims"][0]
    assert batch_llm.calls == 1
    assert len(batch_llm.last_passages) == 1
    assert c["display_label"] == "Has proof"
    assert c["citation"]["source_name"] == "UNESCO World Heritage Centre"

    # 3. IGNCA judged by what the passage says (no website/path gate).
    ignca_doc = SearchResult(
        source_name="IGNCA",
        source_url="https://ignca.gov.in/some-page",
        item_ref="some-page",
        title="IGNCA Page",
        text="The monument at Mahabalipuram was carved during the Pallava dynasty.",
        domain="mythology_oral_tradition",
    )
    out_ignca_doc = verify_input(
        "The monument at Mahabalipuram was carved during the Pallava dynasty.",
        search_adapter=_FakeSearch([ignca_doc]),
        llm_adapter=_BatchLLM(Judgment(label="documented", passage_index=1, quoted_excerpt=ignca_doc.text)),
    )
    assert out_ignca_doc["sentences"][0]["claims"][0]["display_label"] == "Has proof"

    ignca_story = SearchResult(
        source_name="IGNCA",
        source_url="https://ignca.gov.in/Asi_data/14274.pdf",
        item_ref="Asi_data/14274.pdf",
        title="ASI PDF",
        text="According to local legend, a giant built the Mahabalipuram ridge overnight.",
        domain="mythology_oral_tradition",
    )
    out_ignca_story = verify_input(
        "A giant built the Mahabalipuram ridge overnight.",
        search_adapter=_FakeSearch([ignca_story]),
        llm_adapter=_BatchLLM(Judgment(label="documented", passage_index=1, quoted_excerpt=ignca_story.text)),
    )
    assert out_ignca_story["sentences"][0]["claims"][0]["display_label"] == "People's story"

    # 4. sacred-texts.com is ALWAYS People's story only (never Has proof or Records say different).
    st = SearchResult(
        source_name="Internet Sacred Text Archive",
        source_url="https://sacred-texts.com/hin/sample.htm",
        item_ref="hin/sample.htm",
        title="Sample",
        text="King Rajaraja ruled Thanjavur in 1010.",
        domain="mythology_oral_tradition",
        is_folklore=True,
    )
    out_st_doc = verify_input(
        "King Rajaraja ruled Thanjavur in 1010.",
        search_adapter=_FakeSearch([st]),
        llm_adapter=_BatchLLM(Judgment(label="documented", passage_index=1, quoted_excerpt=st.text)),
    )
    out_st_conf = verify_input(
        "King Rajaraja ruled Thanjavur in 1003.",
        search_adapter=_FakeSearch([st]),
        llm_adapter=_BatchLLM(Judgment(label="conflicts_with_record", passage_index=1, quoted_excerpt=st.text)),
    )
    assert out_st_doc["sentences"][0]["claims"][0]["display_label"] == "People's story"
    assert out_st_conf["sentences"][0]["claims"][0]["display_label"] == "People's story"

    # 5. Saved real passages checked FIRST — skips live search completely when matched.
    live_search = _FakeSearch([])
    saved_tanjore = SearchResult(
        source_name="UNESCO World Heritage Centre",
        source_url="https://whc.unesco.org/en/newproperties/meeting=11COM&mode=g",
        item_ref="11COM",
        title="Great Living Chola Temples",
        text=tanjore.text,
        domain="inscriptions_archaeology",
        is_saved_source=True,
        saved_at="2026-12-31",
    )
    out_saved = verify_input(
        "The Brihadisvara temple at Thanjavur was built by King Rajaraja between 1003 and 1010.",
        search_adapter=live_search,
        saved_search_adapter=_FakeSearch([saved_tanjore]),
        llm_adapter=_BatchLLM(Judgment(label="documented", passage_index=1, quoted_excerpt=tanjore.text)),
    )
    cs = out_saved["sentences"][0]["claims"][0]
    assert live_search.calls == 0
    assert cs["display_label"] == "Has proof"
    assert cs["citation"]["is_saved_source"] is True
    assert cs["citation"]["saved_at"] == "2026-12-31"


def test_completed_or_finished_year_must_match_end_of_range(tmp_path):
    import json as _json
    from app.engine.normalize import normalize_text

    excerpt = "The great Temple of Tanjore (Thanjavur) was built between 1003 and 1010 in the reign of the great King Rajaraja."
    search = _FakeSearch(
        [
            SearchResult(
                source_name="UNESCO World Heritage Centre",
                source_url="https://whc.unesco.org/en/newproperties/meeting=11COM&mode=g",
                item_ref="11COM",
                title="Great Living Chola Temples",
                text=excerpt,
                domain="inscriptions_archaeology",
            )
        ]
    )
    llm_doc = _FakeLLM(Judgment(label="documented", quoted_excerpt=excerpt, passage_index=1))

    # 1003 is the START of the 1003-1010 range -> MUST NOT be Has proof!
    r_1003 = verify_input(
        "The big temple in Thanjavur was built by Raja Raja Chola I and completed in 1003.",
        search_adapter=search,
        llm_adapter=llm_doc,
    )
    c_1003 = r_1003["sentences"][0]["claims"][0]
    assert c_1003["display_label"] == "We don't know"
    assert c_1003["reason"] == "mismatch"
    assert any("1003" in str(m["claim_value"]) for m in c_1003["mismatches"])

    # 1010 is the END of the 1003-1010 range -> PASSES Has proof!
    r_1010 = verify_input(
        "The big temple in Thanjavur was built by Raja Raja Chola I and completed in 1010.",
        search_adapter=search,
        llm_adapter=llm_doc,
    )
    c_1010 = r_1010["sentences"][0]["claims"][0]
    assert c_1010["display_label"] == "Has proof"
    assert c_1010["reason"] == "ok"

    # Also test saved_results_path cache returns saved_result_at without calling search or LLM.
    claim = "Hampi was the capital of the Vijayanagara Empire."
    key = hashlib.sha256(normalize_text(claim).encode("utf-8")).hexdigest()
    sr_file = tmp_path / "saved_results.json"
    sr_file.write_text(
        _json.dumps(
            {
                "items": {
                    key: {
                        "label": "documented",
                        "display_label": "Has proof",
                        "reason": "ok",
                        "detected_domain": "inscriptions_archaeology",
                        "citation": {
                            "domain": "inscriptions_archaeology",
                            "source_name": "UNESCO World Heritage Centre",
                            "source_url": "https://whc.unesco.org/document/217892",
                            "item_ref": "document/217892",
                            "excerpt": "Hampi capital of Vijayanagara Empire.",
                            "checked_at": "2026-12-31T00:00:00+00:00",
                            "sha256": hashlib.sha256(b"Hampi capital of Vijayanagara Empire.").hexdigest(),
                        },
                        "saved_at": "2026-12-31",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    no_search = _FakeSearch([])
    r_saved = verify_input(claim, search_adapter=no_search, saved_results_path=sr_file, llm_adapter=None)
    cs = r_saved["sentences"][0]["claims"][0]
    assert no_search.calls == 0
    assert cs["display_label"] == "Has proof"
    assert cs["from_cache"] is True
    assert cs["saved_result_at"] == "2026-12-31"


def test_multilingual_claim_translates_for_check_preserves_original_excerpt():
    class _TranslatingLLM:
        def __init__(self, to_en: str, to_local: str, err: str | None = None) -> None:
            self.to_en = to_en
            self.to_local = to_local
            self.err = err
            self.translate_calls = 0

        def translate_text(self, text: str, target_lang: str, *, mode: str = "to_english"):
            self.translate_calls += 1
            if self.err:
                return None, self.err
            return (self.to_en if mode == "to_english" else self.to_local), None

        def judge(self, claim_text: str, passage: str, source_name: str):
            return Judgment(label="documented", quoted_excerpt=passage, passage_index=1), None

        def judge_batch(self, claim_text: str, passages: list[tuple[str, str]]):
            return Judgment(label="documented", quoted_excerpt=passages[0][1], passage_index=1), None

    excerpt = "The austere and grandiose site of Hampi comprise mainly the remnants of the Capital City of Vijayanagara Empire (14th-16th Cent CE)."
    search = _FakeSearch(
        [
            SearchResult(
                source_name="UNESCO World Heritage Centre",
                source_url="https://whc.unesco.org/document/217892",
                item_ref="document/217892",
                title="Hampi",
                text=excerpt,
                domain="inscriptions_archaeology",
            )
        ]
    )

    # 1. Tamil query translates to English, verifies verbatim English excerpt, returns Tamil summary.
    ta_claim = "ஹம்பி விஜயநகரப் பேரரசின் தலைநகராக இருந்தது."
    llm = _TranslatingLLM(
        to_en="Hampi was the capital of the Vijayanagara Empire.",
        to_local="ஆதாரம் உள்ளது: UNESCO ஆவணம் இதை உறுதிப்படுத்துகிறது.",
    )
    out = verify_input(ta_claim, search_adapter=search, llm_adapter=llm, language="ta")
    c = out["sentences"][0]["claims"][0]
    assert llm.translate_calls == 2
    assert c["display_label"] == "Has proof"
    assert c["claim_text"] == ta_claim
    assert c["translated_query"] == "Hampi was the capital of the Vijayanagara Empire."
    assert c["translated_summary"] == "ஆதாரம் உள்ளது: UNESCO ஆவணம் இதை உறுதிப்படுத்துகிறது."
    assert c["citation"]["excerpt"] == excerpt
    assert c["citation"]["sha256"] == hashlib.sha256(excerpt.encode("utf-8")).hexdigest()

    # 2. English query makes 0 translate calls.
    llm_en = _TranslatingLLM(to_en="unused", to_local="unused")
    out_en = verify_input(
        "Hampi was the capital of the Vijayanagara Empire.",
        search_adapter=search,
        llm_adapter=llm_en,
        language="en",
    )
    assert llm_en.translate_calls == 0
    assert out_en["sentences"][0]["claims"][0]["display_label"] == "Has proof"

    # 3. Translation quota error fails closed honestly.
    llm_err = _TranslatingLLM(to_en="", to_local="", err="quota_error")
    out_err = verify_input(ta_claim, search_adapter=search, llm_adapter=llm_err, language="ta")
    assert out_err["sentences"][0]["claims"][0]["display_label"] == "Could not check right now"
    assert out_err["sentences"][0]["claims"][0]["reason"] == "quota_error"


def test_public_voice_endpoints_return_503_when_sarvam_key_unset():
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.config import load_settings
    from app.main import create_app

    cfg = replace(load_settings(), sarvam_api_key="", local_demo_mode=True, app_env="development")
    client = TestClient(create_app(cfg))
    r_tts = client.post("/public/tts", json={"text": "Hampi", "language": "en"})
    assert r_tts.status_code == 503
    assert r_tts.json()["error"]["code"] == "VOICE_NOT_CONFIGURED"

    r_stt = client.post(
        "/public/stt",
        files={"file": ("a.webm", b"fake-audio-bytes", "audio/webm")},
        data={"language": "ta"},
    )
    assert r_stt.status_code == 503
    assert r_stt.json()["error"]["code"] == "VOICE_NOT_CONFIGURED"


def test_wikipedia_wikidata_discovery_only_cites_approved_sources():
    from app.pipeline import WikipediaDiscoveryAdapter

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "wbsearchentities" in url:
            return httpx.Response(200, json={"search": [{"id": "Q123"}]})
        if "wbgetentities" in url:
            return httpx.Response(
                200,
                json={
                    "entities": {
                        "Q123": {
                            "claims": {
                                "P757": [{"mainsnak": {"datavalue": {"value": "250"}}}],
                                "P856": [{"mainsnak": {"datavalue": {"value": "https://random-blog.example/temple"}}}],
                            }
                        }
                    }
                },
            )
        if "list=search" in url:
            return httpx.Response(200, json={"query": {"search": [{"title": "Brihadisvara Temple"}]}})
        if "prop=extlinks" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "extlinks": [
                                    {"url": "https://random-blog.example/ignore-me"},
                                    {"url": "https://en.wikipedia.org/wiki/Should_Never_Be_Cited"},
                                    {"url": "https://whc.unesco.org/en/list/250/"},
                                ]
                            }
                        }
                    }
                },
            )
        if "api.tavily.com/extract" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://whc.unesco.org/en/list/250/",
                            "raw_content": "The Brihadisvara temple at Thanjavur is a UNESCO World Heritage site.",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    adapter = WikipediaDiscoveryAdapter(
        tavily_api_key="test-key",
        transport=httpx.MockTransport(handler),
    )
    res, err = adapter.search("Brihadisvara temple Thanjavur")
    assert err is None
    assert len(res) == 1
    assert res[0].source_name == "UNESCO World Heritage Centre"
    assert res[0].source_url == "https://whc.unesco.org/en/list/250/"
    assert "wikipedia" not in res[0].source_url.lower()
    assert "wikidata" not in res[0].source_url.lower()


def test_tier2_wikipedia_fallback_never_marks_has_proof():
    from app.pipeline import WikipediaFallbackAdapter

    excerpt = "Amaravati is the capital city of the Indian state of Andhra Pradesh."
    sec_search = _FakeSearch(
        [
            SearchResult(
                source_name="Wikipedia",
                source_url="https://en.wikipedia.org/wiki/Amaravati",
                item_ref="Amaravati",
                title="Amaravati",
                text=excerpt,
                domain="secondary_reference",
                is_identifiable_source=True,
            )
        ]
    )
    llm_doc = _FakeLLM(Judgment(label="documented", quoted_excerpt=excerpt, passage_index=1))

    # 1. Tier 1 empty -> Tier 2 returns secondary_reference ("From Wikipedia"), NOT "Has proof".
    out = verify_input(
        "Amaravati is the capital of Andhra Pradesh.",
        search_adapter=_FakeSearch([]),
        secondary_search_adapter=sec_search,
        llm_adapter=llm_doc,
    )
    c = out["sentences"][0]["claims"][0]
    assert c["label"] == "secondary_reference"
    assert c["display_label"] == "From Wikipedia"
    assert c["citation"]["is_secondary_reference"] is True
    assert c["citation"]["excerpt"] == excerpt
    assert c["citation"]["sha256"] == hashlib.sha256(excerpt.encode("utf-8")).hexdigest()

    # 2. Tier 1 match SKIPS Tier 2 completely.
    sec_unused = _FakeSearch([])
    t1 = _FakeSearch(
        [
            SearchResult(
                source_name="UNESCO World Heritage Centre",
                source_url="https://whc.unesco.org/document/217892",
                item_ref="document/217892",
                title="Hampi",
                text="Hampi was the capital of the Vijayanagara Empire.",
                domain="inscriptions_archaeology",
            )
        ]
    )
    out_t1 = verify_input(
        "Hampi was the capital of the Vijayanagara Empire.",
        search_adapter=t1,
        secondary_search_adapter=sec_unused,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt="Hampi was the capital of the Vijayanagara Empire.", passage_index=1)),
    )
    assert sec_unused.calls == 0
    assert out_t1["sentences"][0]["claims"][0]["display_label"] == "Has proof"

    # 3. God/miracle claim on Wikipedia stays People's story (never factual).
    miracle = "Lord Shiva appeared as a column of fire at Arunachala."
    sec_miracle = _FakeSearch(
        [
            SearchResult(
                source_name="Wikipedia",
                source_url="https://en.wikipedia.org/wiki/Arunachala",
                item_ref="Arunachala",
                title="Arunachala",
                text=miracle,
                domain="secondary_reference",
            )
        ]
    )
    out_m = verify_input(
        miracle,
        search_adapter=_FakeSearch([]),
        secondary_search_adapter=sec_miracle,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt=miracle, passage_index=1)),
    )
    assert out_m["sentences"][0]["claims"][0]["display_label"] == "People's story"

    # 4. Out-of-scope query skips Tier 2 completely.
    sec_oos = _FakeSearch([])
    out_oos = verify_input(
        "Keeping luggage in locker at Tirumala costs money.",
        search_adapter=_FakeSearch([]),
        secondary_search_adapter=sec_oos,
    )
    assert sec_oos.calls == 0
    assert out_oos["sentences"][0]["claims"][0]["reason"] == "out_of_scope"

    # 5. Adapter parses official Wikipedia + Wikidata JSON cleanly.
    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "en.wikipedia.org" in u and "list=search" in u:
            return httpx.Response(200, json={"query": {"search": [{"title": "Amaravati"}]}})
        if "en.wikipedia.org" in u and "prop=extracts" in u:
            return httpx.Response(
                200,
                json={"query": {"pages": {"1": {"title": "Amaravati", "extract": excerpt}}}},
            )
        if "wikidata.org" in u:
            return httpx.Response(
                200,
                json={"search": [{"id": "Q19843400", "label": "Amaravati", "description": "capital of Andhra Pradesh, India"}]},
            )
        return httpx.Response(404)

    live_a = WikipediaFallbackAdapter(transport=httpx.MockTransport(handler))
    res, err = live_a.search("Amaravati capital Andhra Pradesh")
    assert err is None and len(res) == 2
    assert {r.source_name for r in res} == {"Wikipedia", "Wikidata"}


def test_conversational_filler_words_stripped_for_search():
    from app.pipeline.adapters import clean_conversational_query, extract_search_terms

    raw = "Hey bro, my tour guide told me Tanjavur was built in 1900s, is that true?"
    assert clean_conversational_query(raw) == "Tanjavur was built in 1900s"
    terms = [t.lower() for t in extract_search_terms(raw)]
    assert "tanjavur" in terms
    for bad in ("hey", "bro", "guide", "tour", "told", "true"):
        assert bad not in terms
