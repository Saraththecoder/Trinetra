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


def test_passage_must_mention_claim_entity_with_spelling_variants():
    from app.pipeline.verify import passage_mentions_entity
    assert passage_mentions_entity("Big temple in Thanjavur built by Raja Raja Chola.", "Tanjore temple inscription dates to 1010.") is True
    assert passage_mentions_entity("Krishnadevaraya built the Annamalaiyar tower.", "The Arunachaleswarar east gopuram was started under Krishna Deva Raya.") is True
    assert passage_mentions_entity("Krishnadevaraya built the Annamalaiyar tower.", "6 inches tall ceramic bear ornament.") is False
    assert passage_mentions_entity("Secret tunnel from Tiruvannamalai to Chidambaram.", "12 For it is shameful to speak of secret things.") is False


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


def test_same_subject_blocks_sister_temple_and_partial_belief_support():
    from app.pipeline.verify import passage_mentions_entity

    # Sister temple (Gangaikonda / Rajendra) must NOT match Thanjavur claim!
    sister_passage = "The second Brihadisvara temple complex built by Rajendra I, was completed in 1035."
    assert passage_mentions_entity(
        "The big temple in Thanjavur was built by Raja Raja Chola I and completed in 1003.",
        sister_passage,
    ) is False

    # Same-subject=False blocks conflicts_with_record
    search_sister = _FakeSearch(
        [
            SearchResult(
                source_name="UNESCO World Heritage Centre",
                source_url="https://whc.unesco.org/en/list/250/",
                item_ref="list/250",
                title="Great Living Chola Temples",
                text=sister_passage,
                domain="inscriptions_archaeology",
            )
        ]
    )
    llm_diff = _FakeLLM(Judgment(label="conflicts_with_record", quoted_excerpt=sister_passage, same_subject=False))
    r1 = verify_input("The big temple in Thanjavur was built by Raja Raja Chola I and completed in 1003.", search_adapter=search_sister, llm_adapter=llm_diff)
    assert r1["sentences"][0]["claims"][0]["display_label"] == "We don't know"

    # "appeared as a hill" does NOT support "appeared as a column of fire"
    hill_passage = "Lord Shiva appeared in the form of a hill, Arunachala at Tiruvannamalai in Tamil Nadu."
    search_hill = _FakeSearch(
        [
            SearchResult(
                source_name="IGNCA",
                source_url="https://ignca.gov.in/archives/sample",
                item_ref="archives/sample",
                title="Sample",
                text=hill_passage,
                domain="mythology_oral_tradition",
                is_folklore=True,
            )
        ]
    )
    llm_partial = _FakeLLM(
        Judgment(
            label="local_tradition",
            quoted_excerpt=hill_passage,
            same_subject=True,
            directly_matches_claim=False,
        )
    )
    r2 = verify_input("Lord Shiva appeared as a column of fire at Arunachala.", search_adapter=search_hill, llm_adapter=llm_partial)
    assert r2["sentences"][0]["claims"][0]["display_label"] == "We don't know"
    assert r2["sentences"][0]["claims"][0]["reason"] == "not_direct_support"


def test_ignca_scholarly_can_prove_story_stays_peoples_story_sacred_texts_never():
    # 1. Identifiable ASI PDF on ignca.gov.in/Asi_data/ CAN support Has proof.
    asi_text = "Most of the monuments at Mahabalipuram were hewn in the reign of Mamalla, about A.D. 610-640."
    search_asi = _FakeSearch(
        [
            SearchResult(
                source_name="IGNCA",
                source_url="https://ignca.gov.in/Asi_data/14274.pdf",
                item_ref="Asi_data/14274.pdf",
                title="ASI Report on Mahabalipuram",
                text=asi_text,
                domain="mythology_oral_tradition",
                is_folklore=False,
            )
        ]
    )
    r_asi = verify_input(
        "Most of the monuments at Mahabalipuram were hewn in the reign of Mamalla, about A.D. 610-640.",
        search_adapter=search_asi,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt=asi_text, covers_all_parts=True)),
    )
    assert r_asi["sentences"][0]["claims"][0]["display_label"] == "Has proof"

    # 2. Non-ASI general IGNCA page without scholarly markers -> We don't know (unsure)
    search_unsure = _FakeSearch(
        [
            SearchResult(
                source_name="IGNCA",
                source_url="https://ignca.gov.in/random-page",
                item_ref="random-page",
                title="Event Note",
                text="Rajaraja Chola built the Thanjavur temple in 1010.",
                domain="mythology_oral_tradition",
                is_folklore=False,
            )
        ]
    )
    r_unsure = verify_input(
        "Rajaraja Chola built the Thanjavur temple in 1010.",
        search_adapter=search_unsure,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt="Rajaraja Chola built the Thanjavur temple in 1010.")),
    )
    assert r_unsure["sentences"][0]["claims"][0]["display_label"] == "We don't know"
    assert r_unsure["sentences"][0]["claims"][0]["reason"] == "unverified_ignca_source"

    # 2b. ASI/scholarly IGNCA PDF recording a legend/story stays People's story
    story_text = "According to local legend, a sacred king dreamed of the temple at Mahabalipuram."
    search_asi_story = _FakeSearch(
        [
            SearchResult(
                source_name="IGNCA",
                source_url="https://ignca.gov.in/Asi_data/14274.pdf",
                item_ref="Asi_data/14274.pdf",
                title="ASI Report on Mahabalipuram",
                text=story_text,
                domain="mythology_oral_tradition",
                is_folklore=False,
            )
        ]
    )
    r_asi_story = verify_input(
        "A sacred king dreamed of the temple at Mahabalipuram.",
        search_adapter=search_asi_story,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt=story_text, covers_all_parts=True)),
    )
    assert r_asi_story["sentences"][0]["claims"][0]["display_label"] == "People's story"

    # 2c. sacred-texts.com stays People's story ONLY (never Has proof or Records say different)
    st_text = "King Rajaraja ruled Thanjavur in 1010."
    search_st = _FakeSearch(
        [
            SearchResult(
                source_name="Internet Sacred Text Archive",
                source_url="https://sacred-texts.com/hin/sample.htm",
                item_ref="hin/sample.htm",
                title="Sample Sacred Text",
                text=st_text,
                domain="mythology_oral_tradition",
                is_folklore=True,
            )
        ]
    )
    r_st_doc = verify_input(
        "King Rajaraja ruled Thanjavur in 1010.",
        search_adapter=search_st,
        llm_adapter=_FakeLLM(Judgment(label="documented", quoted_excerpt=st_text, covers_all_parts=True)),
    )
    assert r_st_doc["sentences"][0]["claims"][0]["display_label"] == "People's story"
    r_st_conf = verify_input(
        "King Rajaraja ruled Thanjavur in 1003.",
        search_adapter=search_st,
        llm_adapter=_FakeLLM(Judgment(label="conflicts_with_record", quoted_excerpt=st_text)),
    )
    assert r_st_conf["sentences"][0]["claims"][0]["display_label"] == "People's story"

    # 3. Missing dates / incomplete support rejected even when LLM returned documented
    partial_thanjavur = "The Brihadisvara temple at Thanjavur was built by King Rajaraja."
    search_partial = _FakeSearch(
        [
            SearchResult(
                source_name="UNESCO World Heritage Centre",
                source_url="https://whc.unesco.org/en/list/250/",
                item_ref="list/250",
                title="Great Living Chola Temples",
                text=partial_thanjavur,
                domain="inscriptions_archaeology",
            )
        ]
    )
    r_incomplete = verify_input(
        "The Brihadisvara temple at Thanjavur was built by King Rajaraja between 1003 and 1010.",
        search_adapter=search_partial,
        llm_adapter=_FakeLLM(
            Judgment(
                label="documented",
                quoted_excerpt=partial_thanjavur,
                covers_all_parts=False,
            )
        ),
    )
    assert r_incomplete["sentences"][0]["claims"][0]["display_label"] == "We don't know"
    assert r_incomplete["sentences"][0]["claims"][0]["reason"] == "incomplete_support"

    # 4. Prefers English UNESCO over Hindi UNESCO and over IGNCA (even with LLM)
    hindi_unesco = SearchResult(
        source_name="UNESCO World Heritage Centre",
        source_url="https://whc.unesco.org/en/list/250",
        item_ref="list/250-hi",
        title="UNESCO Hindi",
        text="इस स्थल में तीन महान मंदिर हैं।",
        domain="inscriptions_archaeology",
    )
    eng_ignca = SearchResult(
        source_name="IGNCA",
        source_url="https://ignca.gov.in/Asi_data/250.pdf",
        item_ref="Asi_data/250.pdf",
        title="ASI Chola Temples",
        text="The Great Living Chola Temples are a UNESCO World Heritage site in Tamil Nadu.",
        domain="mythology_oral_tradition",
    )
    eng_unesco = SearchResult(
        source_name="UNESCO World Heritage Centre",
        source_url="https://whc.unesco.org/en/list/250/",
        item_ref="list/250",
        title="UNESCO English",
        text="The Great Living Chola Temples are a UNESCO World Heritage site in Tamil Nadu.",
        domain="inscriptions_archaeology",
    )
    r_pref = verify_input(
        "The Great Living Chola Temples are a UNESCO World Heritage site in Tamil Nadu.",
        search_adapter=_FakeSearch([hindi_unesco, eng_ignca, eng_unesco]),
        llm_adapter=_FakeLLM(
            Judgment(
                label="documented",
                quoted_excerpt="The Great Living Chola Temples are a UNESCO World Heritage site in Tamil Nadu.",
                covers_all_parts=True,
            )
        ),
    )
    assert r_pref["sentences"][0]["claims"][0]["citation"]["source_name"] == "UNESCO World Heritage Centre"
    assert "UNESCO World Heritage site" in r_pref["sentences"][0]["claims"][0]["citation"]["excerpt"]
