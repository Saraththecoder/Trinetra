"""Trinetra FastAPI application."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import secrets
import time
import uuid
from collections import defaultdict, deque
from dataclasses import replace
from typing import Optional

import httpx
import jwt
from fastapi import Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import AuthUser, get_current_user, require_auditor
from .config import MANIFEST_PATH, ROOT_DIR, Settings, load_settings
from .csv_import import validate_records_csv
from .domain_router import classify_domain
from .domains import load_domains_registry
from .engine.rewrite import build_rewrite, build_rewrite_template
from .engine.verdict import check_script, sentence_summary
from .errors import AppError, error_response
from .export import render_export_markdown, render_export_txt
from .grounded_verify import build_site_query, verify_claim_with_grounding
from .llm import make_entailment_fn
from .local_demo import DEMO_JWT_SECRET, LocalDemoRepository
from .pipeline import (
    APPROVED_SOURCES,
    ArchiveOrgSearchAdapter,
    CompositeSearchAdapter,
    OpenAICompatLLMAdapter,
    REVIEW_NOTICE,
    SIMPLE_LABELS,
    SavedSourcesSearchAdapter,
    TTLCache,
    TavilySearchAdapter,
    WikipediaDiscoveryAdapter,
    WikipediaFallbackAdapter,
    verify_input,
)
from .pipeline.extras import find_nearby_site, suggest_follow_up_questions
from .repository import PostgresRepository
from .schemas import (
    CheckScriptRequest,
    NearMeRequest,
    PublicCheckRequest,
    PublicTTSRequest,
    ReviewRecordRequest,
    ReviewSourceRequest,
    UpdateClaimRequest,
    VisitorQueryRequest,
)


def _check_manifest_ok() -> tuple[bool, str]:
    if not MANIFEST_PATH.exists():
        return False, "data/manifest.json missing"
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        root = MANIFEST_PATH.parent.parent
        for entry in manifest.get("files", []):
            target = root / entry["path"]
            if not target.exists():
                return False, f"Missing file: {entry['path']}"
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            if digest != entry.get("sha256"):
                return False, f"Hash mismatch: {entry['path']}"
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


def create_app(settings: Optional[Settings] = None, repository=None) -> FastAPI:
    cfg = settings or load_settings()
    if cfg.local_demo_mode and cfg.app_env == "production":
        raise RuntimeError("LOCAL_DEMO_MODE cannot be enabled when APP_ENV=production.")
    if cfg.local_demo_mode:
        cfg = replace(cfg, supabase_jwt_secret=cfg.supabase_jwt_secret or DEMO_JWT_SECRET)
        fixture_csv = MANIFEST_PATH.parent / "fixtures" / "fictional_records.csv"
        repository = repository or LocalDemoRepository(fixture_csv)

    app = FastAPI(title="Trinetra API", version="0.1.0")
    app.state.settings = cfg
    app.state.repository = repository or PostgresRepository(cfg.database_url, cfg.app_env)
    app.state.entailment_fn = make_entailment_fn(cfg)
    app.state.pipeline_cache = TTLCache(max_items=512, ttl_seconds=3600.0)
    search_adapters = []
    if cfg.tavily_api_key:
        search_adapters.append(
            TavilySearchAdapter(
                api_key=cfg.tavily_api_key,
                limit=2,
                timeout_seconds=min(cfg.request_timeout_seconds, 7.0),
            )
        )
    search_adapters.append(
        ArchiveOrgSearchAdapter(
            limit=2, timeout_seconds=min(cfg.request_timeout_seconds, 5.0)
        )
    )
    if cfg.tavily_api_key:
        search_adapters.append(
            WikipediaDiscoveryAdapter(
                tavily_api_key=cfg.tavily_api_key,
                max_urls=2,
                timeout_seconds=min(cfg.request_timeout_seconds, 5.0),
            )
        )
    app.state.saved_search_adapter = SavedSourcesSearchAdapter(
        ROOT_DIR / "data" / "saved_sources.json"
    )
    app.state.saved_results_path = ROOT_DIR / "data" / "saved_results.json"
    app.state.secondary_search_adapter = WikipediaFallbackAdapter(
        limit=2, timeout_seconds=min(cfg.request_timeout_seconds, 6.0)
    )
    app.state.search_adapter = CompositeSearchAdapter(search_adapters)
    app.state.llm_adapter = (
        OpenAICompatLLMAdapter(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
        if cfg.llm_configured
        else None
    )
    # ponytail: in-memory sliding-window rate limiter; swap for Redis when running multiple workers.
    buckets: dict[str, deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def request_guard_middleware(request: Request, call_next):
        incoming_id = request.headers.get("X-Request-Id", "").strip()
        request_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        request.state.request_id = request_id

        # Rate limit everything except liveness check.
        if request.url.path != "/health" and cfg.rate_limit_per_minute > 0:
            auth_hdr = request.headers.get("Authorization", "")
            if auth_hdr.startswith("Bearer "):
                key = "tok:" + hashlib.sha256(auth_hdr.encode("utf-8")).hexdigest()[:16]
            else:
                host = request.client.host if request.client else "unknown"
                key = f"ip:{host}"
            now = time.monotonic()
            window = buckets[key]
            while window and now - window[0] > 60.0:
                window.popleft()
            if len(window) >= cfg.rate_limit_per_minute:
                return error_response(
                    request,
                    429,
                    "RATE_LIMITED",
                    "Too many requests. Please slow down and try again.",
                    headers={"Retry-After": "60"},
                )
            window.append(now)

        req_timeout = (
            max(cfg.request_timeout_seconds, 45.0)
            if request.url.path in {"/public/check", "/public/stt", "/public/tts"}
            else cfg.request_timeout_seconds
        )
        try:
            response = await asyncio.wait_for(
                call_next(request),
                timeout=req_timeout,
            )
        except asyncio.TimeoutError:
            return error_response(
                request,
                504,
                "REQUEST_TIMEOUT",
                "The request exceeded the server timeout.",
            )

        response.headers["X-Request-Id"] = request_id
        return response

    # Register CORS AFTER request_guard_middleware so it wraps 429/504 responses too.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        return error_response(request, exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        details = [
            {"loc": list(e.get("loc", ())), "msg": e.get("msg", "")} for e in exc.errors()
        ]
        return error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "Request validation failed.",
            details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException):
        return error_response(request, exc.status_code, f"HTTP_{exc.status_code}", str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        return error_response(request, 500, "INTERNAL_ERROR", "An unexpected error occurred.")

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "env": cfg.app_env,
            "fixtures_allowed": cfg.allow_fixtures,
            "live_llm_enabled": cfg.llm_configured,
            "live_search_enabled": cfg.live_search_configured,
        }

    @app.get("/health/ready")
    def health_ready(request: Request):
        manifest_ok, manifest_msg = _check_manifest_ok()
        db_ok = False
        db_msg = "not checked"
        try:
            db_ok = bool(request.app.state.repository.ping())
            db_msg = "ok" if db_ok else "unreachable"
        except Exception as exc:
            db_msg = str(exc)

        if not (manifest_ok and db_ok):
            return JSONResponse(
                status_code=503,
                content={
                    "status": "not_ready",
                    "checks": {
                        "database": {"ok": db_ok, "detail": db_msg},
                        "manifest": {"ok": manifest_ok, "detail": manifest_msg},
                    },
                    "request_id": request.state.request_id,
                },
            )
        return {
            "status": "ready",
            "checks": {
                "database": {"ok": True, "detail": "ok"},
                "manifest": {"ok": True, "detail": "ok"},
            },
            "fixtures_allowed": cfg.allow_fixtures,
        }

    # ------------------------------------------------------------------
    # Public Visitor endpoints (NO sign-in required; main user flow)
    # ------------------------------------------------------------------

    @app.get("/public/sources")
    def public_sources():
        return {"sources": list(APPROVED_SOURCES)}

    @app.post("/public/check")
    def public_check(payload: PublicCheckRequest, request: Request):
        result = verify_input(
            payload.query,
            search_adapter=request.app.state.search_adapter,
            saved_search_adapter=request.app.state.saved_search_adapter,
            saved_results_path=request.app.state.saved_results_path,
            secondary_search_adapter=request.app.state.secondary_search_adapter,
            llm_adapter=request.app.state.llm_adapter,
            cache=request.app.state.pipeline_cache,
            language=payload.language,
        )
        # Attach 3 neutral, location-scoped follow-up questions based on checked claim.
        first_domain = "archives_history"
        first_label = "unverified"
        subject_query = payload.query
        if result["sentences"] and result["sentences"][0]["claims"]:
            c0 = result["sentences"][0]["claims"][0]
            first_domain = c0["detected_domain"]
            first_label = c0["label"]
            subject_query = c0.get("translated_query") or c0.get("claim_text") or payload.query
        result["follow_up_questions"] = suggest_follow_up_questions(
            first_domain, first_label, subject_query
        )
        return result

    @app.post("/public/near-me")
    def public_near_me(payload: NearMeRequest):
        # Coordinates are NOT logged, cached, or stored.
        match = find_nearby_site(payload.lat, payload.lon)
        if match is None:
            return {
                "matched": False,
                "suggested_site": None,
                "message": "No pilot heritage site found near your current location.",
            }
        return {
            "matched": True,
            "suggested_site": match,
            "message": f"Confirm if you are visiting {match['name']}.",
        }

    _SARVAM_LANG_MAP = {
        "en": "en-IN",
        "ta": "ta-IN",
        "hi": "hi-IN",
        "te": "te-IN",
        "kn": "kn-IN",
    }

    @app.post("/public/stt")
    async def public_stt(
        file: UploadFile = File(...),
        language: str = Form(default="en"),
    ):
        if not cfg.sarvam_api_key:
            raise AppError(
                503,
                "VOICE_NOT_CONFIGURED",
                "Voice input requires SARVAM_API_KEY on the server.",
            )
        audio_bytes = await file.read()
        if not audio_bytes:
            raise AppError(400, "EMPTY_AUDIO", "No audio data received.")
        if len(audio_bytes) > 5 * 1024 * 1024:
            raise AppError(413, "AUDIO_TOO_LARGE", "Audio clip must be under 5 MB (30s max).")
        lang_code = _SARVAM_LANG_MAP.get((language or "en").strip().lower(), "en-IN")
        raw_mime = (file.content_type or "audio/wav").split(";", 1)[0].strip().lower()
        ext_map = {
            "audio/wav": "wav",
            "audio/x-wav": "wav",
            "audio/wave": "wav",
            "audio/webm": "webm",
            "audio/ogg": "ogg",
            "audio/mp4": "mp4",
            "audio/mpeg": "mp3",
        }
        mime = raw_mime if raw_mime in ext_map else "audio/wav"
        filename = f"recording.{ext_map.get(mime, 'wav')}"
        form_data = {"model": "saaras:v4", "mode": "transcribe", "language_code": lang_code}
        files = {"file": (filename, audio_bytes, mime)}
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(
                    "https://api.sarvam.ai/speech-to-text",
                    headers={"api-subscription-key": cfg.sarvam_api_key},
                    files=files,
                    data=form_data,
                )
        except Exception as exc:
            raise AppError(502, "STT_FAILED", f"Speech service error: {exc}") from exc
        if resp.status_code >= 400:
            detail = (resp.text or "").strip().replace("\n", " ")[:220]
            raise AppError(
                502,
                "STT_FAILED",
                f"Speech service returned HTTP {resp.status_code}: {detail}" if detail else f"Speech service returned HTTP {resp.status_code}.",
            )
        payload = resp.json()
        return {
            "transcript": str(payload.get("transcript") or "").strip(),
            "language_code": str(payload.get("language_code") or lang_code),
        }

    @app.post("/public/tts")
    async def public_tts(payload: PublicTTSRequest):
        if not cfg.sarvam_api_key:
            raise AppError(
                503,
                "VOICE_NOT_CONFIGURED",
                "Voice playback requires SARVAM_API_KEY on the server.",
            )
        lang_code = _SARVAM_LANG_MAP.get(payload.language, "en-IN")
        body = {
            "text": payload.text.strip()[:2500],
            "language_code": lang_code,
            "model": "bulbul:v4-flash",
            "pace": 0.95,
        }
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(
                    "https://api.sarvam.ai/text-to-speech",
                    headers={
                        "api-subscription-key": cfg.sarvam_api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except Exception as exc:
            raise AppError(502, "TTS_FAILED", f"Voice synthesis error: {exc}") from exc
        if resp.status_code >= 400:
            detail = (resp.text or "").strip().replace("\n", " ")[:220]
            raise AppError(
                502,
                "TTS_FAILED",
                f"Voice synthesis returned HTTP {resp.status_code}: {detail}" if detail else f"Voice synthesis returned HTTP {resp.status_code}.",
            )
        audios = resp.json().get("audios") or []
        if not audios:
            raise AppError(502, "TTS_FAILED", "Voice synthesis returned empty audio.")
        wav_bytes = base64.b64decode(audios[0])
        return Response(content=wav_bytes, media_type="audio/wav")

    @app.get("/public/scripts/{share_token}")
    def get_shared_script(share_token: str, request: Request):
        script = request.app.state.repository.get_shared_script(share_token)
        if script.get("has_fixture_evidence") and not cfg.allow_fixtures:
            raise AppError(404, "NOT_FOUND", "Shared script not found.")
        sentences_out = []
        for sent in script.get("sentences", []):
            claims_out = []
            for c in sent.get("claims", []):
                claims_out.append(
                    {
                        "claim_text": c.get("claim_text"),
                        "label": c.get("label"),
                        "display_label": SIMPLE_LABELS.get(c.get("label", "unverified"), "We don't know"),
                        "citation": c.get("citation"),
                        "rewrite_text": c.get("rewrite_text"),
                        "mismatches": c.get("mismatches", []),
                    }
                )
            sentences_out.append(
                {
                    "sentence_index": sent["sentence_index"],
                    "sentence_text": sent["sentence_text"],
                    "summary_label": sent["summary_label"],
                    "summary_display_label": SIMPLE_LABELS.get(sent["summary_label"], "We don't know"),
                    "claims": claims_out,
                }
            )
        return {
            "title": script["title"],
            "site_id": script["site_id"],
            "language": script["language"],
            "test_data": bool(script.get("has_fixture_evidence")),
            "review_notice": REVIEW_NOTICE,
            "sentences": sentences_out,
        }

    # ------------------------------------------------------------------
    # Auth info
    # ------------------------------------------------------------------

    @app.get("/auth/me")
    def auth_me(user: AuthUser = Depends(get_current_user)):
        return {
            "user_id": user.user_id,
            "email": user.email,
            "role": user.role,
            "site_id": user.site_id,
            "app_env": cfg.app_env,
            "fixtures_allowed": cfg.allow_fixtures,
            "live_llm_enabled": cfg.llm_configured,
            "live_search_enabled": cfg.live_search_configured,
        }

    if cfg.local_demo_mode and cfg.app_env != "production":

        @app.post("/auth/local-demo-login")
        def local_demo_login(role: str = Query(default="guide", pattern="^(guide|auditor)$")):
            sub = "demo-auditor" if role == "auditor" else "demo-guide"
            email = f"{role}@demo.example.invalid"
            token = jwt.encode(
                {"sub": sub, "email": email, "aud": "authenticated"},
                cfg.supabase_jwt_secret,
                algorithm="HS256",
            )
            return {
                "access_token": token,
                "role": role,
                "email": email,
                "test_data": True,
            }

    # ------------------------------------------------------------------
    # Guide script checking, editing, approval, export
    # ------------------------------------------------------------------

    @app.post("/guide/check-script")
    def guide_check_script(
        payload: CheckScriptRequest,
        request: Request,
        user: AuthUser = Depends(get_current_user),
    ):
        if len(payload.script) > cfg.max_script_chars:
            raise AppError(
                413,
                "SCRIPT_TOO_LARGE",
                f"Script exceeds maximum length of {cfg.max_script_chars} characters.",
            )
        repo = request.app.state.repository
        records = repo.load_reviewed_records(
            payload.site_id,
            payload.language,
            cfg.allow_fixtures,
        )
        result = check_script(
            payload.script,
            records=records,
            site_id=payload.site_id,
            language=payload.language,
            allow_fixtures=cfg.allow_fixtures,
            live_llm_enabled=cfg.llm_configured,
            entailment_fn=request.app.state.entailment_fn,
        )
        saved = repo.save_script_check(
            user_id=user.user_id,
            title=payload.title.strip() or "Untitled script",
            raw_script=payload.script,
            result=result,
        )
        # Auto-route every claim to its domain; for unverified in-scope claims,
        # optionally check the domain's allowlisted sources via grounded search (Option A).
        for sent in saved.get("sentences", []):
            for claim in sent.get("claims", []):
                route = classify_domain(claim["claim_text"])
                claim["detected_domain"] = route.domain
                claim["out_of_scope"] = route.out_of_scope
                claim["domain_reason"] = route.reason
                claim["site_search_query"] = (
                    None if route.out_of_scope else build_site_query(claim["claim_text"], route.domain)
                )
                if (
                    claim["label"] == "unverified"
                    and not route.out_of_scope
                    and cfg.live_search_configured
                ):
                    grounded = verify_claim_with_grounding(
                        claim["claim_text"],
                        route.domain,
                        cfg,
                    )
                    if grounded:
                        claim["label"] = grounded["label"]
                        claim["match_method"] = grounded["match_method"]
                        if grounded.get("verdict_status"):
                            claim["verdict_status"] = grounded["verdict_status"]
                        claim["mismatches"] = grounded.get("mismatches", [])
                        if grounded.get("quoted_evidence"):
                            claim["quoted_evidence"] = grounded["quoted_evidence"]
                        if grounded.get("citation"):
                            claim["citation"] = grounded["citation"]
                            claim["rewrite_template"] = build_rewrite_template(grounded["label"])
                            claim["rewrite_text"] = build_rewrite(
                                grounded["label"],
                                claim["claim_text"],
                                grounded["citation"]["source_name"],
                                grounded["citation"]["record_ref"],
                            )
            sent["summary_label"] = sentence_summary([c["label"] for c in sent.get("claims", [])])
        saved["live_search_enabled"] = cfg.live_search_configured
        return saved

    @app.post("/visitor/query")
    def visitor_query(
        payload: VisitorQueryRequest,
        request: Request,
        user: AuthUser = Depends(get_current_user),
    ):
        """Secondary flow: single visitor query reusing the exact same verdict engine."""
        repo = request.app.state.repository
        records = repo.load_reviewed_records(
            payload.site_id,
            payload.language,
            cfg.allow_fixtures,
        )
        result = check_script(
            payload.query,
            records=records,
            site_id=payload.site_id,
            language=payload.language,
            allow_fixtures=cfg.allow_fixtures,
            live_llm_enabled=cfg.llm_configured,
            entailment_fn=request.app.state.entailment_fn,
        )
        sentences_out = []
        follow_ups: list[str] = []
        for sent in result.sentences:
            claims_out = []
            for c in sent.claims:
                route = classify_domain(c.claim_text)
                item = {
                    "sentence_index": c.sentence_index,
                    "claim_index": c.claim_index,
                    "claim_text": c.claim_text,
                    "label": c.label,
                    "match_method": c.match_method,
                    "verdict_status": c.verdict_status,
                    "citation": c.citation,
                    "near_matches": c.near_matches,
                    "mismatches": c.mismatches,
                    "quoted_evidence": c.quoted_evidence,
                    "rewrite_text": c.rewrite_text,
                    "detected_domain": route.domain,
                    "out_of_scope": route.out_of_scope,
                    "domain_reason": route.reason,
                }
                if (
                    item["label"] == "unverified"
                    and not route.out_of_scope
                    and cfg.live_search_configured
                ):
                    grounded = verify_claim_with_grounding(c.claim_text, route.domain, cfg)
                    if grounded:
                        item["label"] = grounded["label"]
                        item["match_method"] = grounded["match_method"]
                        if grounded.get("verdict_status"):
                            item["verdict_status"] = grounded["verdict_status"]
                        item["mismatches"] = grounded.get("mismatches", [])
                        item["quoted_evidence"] = grounded.get("quoted_evidence")
                        item["citation"] = grounded.get("citation")
                if item["near_matches"] and not route.out_of_scope:
                    top_ref = item["near_matches"][0]["record_ref"]
                    follow_ups.append(f"Review related record {top_ref} in the Records tab.")
                elif item["citation"]:
                    follow_ups.append(
                        f"Check source {item['citation']['source_name']} ({item['citation']['record_ref']})."
                    )
                claims_out.append(item)
            sentences_out.append(
                {
                    "sentence_index": sent.sentence_index,
                    "sentence_text": sent.sentence_text,
                    "summary_label": sentence_summary([x["label"] for x in claims_out]),
                    "claims": claims_out,
                }
            )
        return {
            "query": payload.query,
            "site_id": payload.site_id,
            "language": payload.language,
            "test_data": result.has_fixture_evidence,
            "live_llm_enabled": cfg.llm_configured,
            "live_search_enabled": cfg.live_search_configured,
            "sentences": sentences_out,
            # Optional follow-up suggestions come last.
            "follow_up_suggestions": list(dict.fromkeys(follow_ups))[:3],
        }

    @app.get("/guide/scripts")
    def list_scripts(request: Request, user: AuthUser = Depends(get_current_user)):
        return {
            "scripts": request.app.state.repository.list_scripts(
                user_id=user.user_id,
                is_auditor=(user.role == "auditor"),
            )
        }

    @app.get("/guide/scripts/{script_id}")
    def get_script(script_id: str, request: Request, user: AuthUser = Depends(get_current_user)):
        return request.app.state.repository.get_script(
            script_id,
            user_id=user.user_id,
            is_auditor=(user.role == "auditor"),
        )

    @app.patch("/guide/scripts/{script_id}/claims/{claim_id}")
    def update_claim(
        script_id: str,
        claim_id: str,
        payload: UpdateClaimRequest,
        request: Request,
        user: AuthUser = Depends(get_current_user),
    ):
        if payload.rewrite_text is None and payload.verdict_action is None:
            raise AppError(400, "EMPTY_UPDATE", "Provide rewrite_text or verdict_action.")
        return request.app.state.repository.update_script_claim(
            script_id=script_id,
            claim_id=claim_id,
            user_id=user.user_id,
            is_auditor=(user.role == "auditor"),
            rewrite_text=payload.rewrite_text,
            verdict_action=payload.verdict_action,
        )

    @app.post("/guide/scripts/{script_id}/approve")
    def approve_script(script_id: str, request: Request, user: AuthUser = Depends(get_current_user)):
        return request.app.state.repository.approve_script(
            script_id=script_id,
            user_id=user.user_id,
            is_auditor=(user.role == "auditor"),
        )

    @app.post("/guide/scripts/{script_id}/share")
    def share_script(script_id: str, request: Request, user: AuthUser = Depends(get_current_user)):
        return request.app.state.repository.create_share_token(
            script_id=script_id,
            user_id=user.user_id,
            is_auditor=(user.role == "auditor"),
            token=secrets.token_urlsafe(18),
        )

    @app.get("/guide/scripts/{script_id}/export")
    def export_script(
        script_id: str,
        request: Request,
        format: str = Query(default="markdown", pattern="^(markdown|txt|json)$"),
        user: AuthUser = Depends(get_current_user),
    ):
        script = request.app.state.repository.get_script(
            script_id,
            user_id=user.user_id,
            is_auditor=(user.role == "auditor"),
        )
        if script.get("has_fixture_evidence") and not cfg.allow_fixtures:
            raise AppError(403, "FIXTURE_BLOCKED", "Fixture-backed scripts cannot be exported in production.")
        if script.get("status") != "approved":
            raise AppError(409, "SCRIPT_NOT_APPROVED", "Approve the script before exporting.")

        if format == "json":
            return script
        if format == "txt":
            return PlainTextResponse(
                render_export_txt(script),
                media_type="text/plain; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="trinetra-{script_id}.txt"'},
            )
        return PlainTextResponse(
            render_export_markdown(script),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="trinetra-{script_id}.md"'},
        )

    # ------------------------------------------------------------------
    # Records: list, CSV import, auditor review, history
    # ------------------------------------------------------------------

    @app.get("/records")
    def list_records(
        request: Request,
        site_id: Optional[str] = Query(default=None),
        language: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        user: AuthUser = Depends(get_current_user),
    ):
        rows = request.app.state.repository.list_records(
            site_id=site_id,
            language=language,
            status=status,
            allow_fixtures=cfg.allow_fixtures,
            is_auditor=(user.role == "auditor"),
        )
        return {
            "records": rows,
            "test_data": any(bool(r.get("is_fixture")) for r in rows),
        }

    @app.post("/records/import")
    async def import_records(
        request: Request,
        site_id: str = Query(default="tiruvannamalai", pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$"),
        language: str = Query(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$"),
        file: UploadFile = File(...),
        user: AuthUser = Depends(require_auditor),
    ):
        raw = await file.read(cfg.max_csv_bytes + 1)
        filename = (file.filename or "import.csv").strip()
        validated = validate_records_csv(
            raw,
            filename=filename,
            max_bytes=cfg.max_csv_bytes,
            max_rows=cfg.max_csv_rows,
            allow_fixtures=cfg.allow_fixtures,
            manifest_path=MANIFEST_PATH,
        )
        if not validated.accepted_rows:
            raise AppError(
                422,
                "CSV_IMPORT_INVALID",
                "No valid rows found in CSV upload.",
                validated.errors,
            )
        return request.app.state.repository.create_import_batch_and_records(
            site_id=site_id,
            language=language,
            filename=filename,
            file_sha256=validated.file_sha256,
            manifest_verified=validated.manifest_verified,
            row_count=validated.row_count,
            accepted_rows=validated.accepted_rows,
            errors=validated.errors,
            is_fixture=validated.contains_fixture,
            imported_by=user.user_id,
        )

    @app.post("/records/{record_id}/review")
    def review_record(
        record_id: str,
        payload: ReviewRecordRequest,
        request: Request,
        user: AuthUser = Depends(require_auditor),
    ):
        reviewer = (payload.reviewer or user.email or user.user_id).strip()
        if not reviewer:
            raise AppError(422, "REVIEWER_REQUIRED", "A reviewer identifier is required.")
        return request.app.state.repository.review_record(
            record_id=record_id,
            action=payload.action,
            reviewer=reviewer,
            reviewed_by=user.user_id,
            note=payload.note,
            superseded_by=payload.superseded_by,
            allow_fixtures=cfg.allow_fixtures,
        )

    @app.get("/records/{record_id}/history")
    def record_history(
        record_id: str,
        request: Request,
        user: AuthUser = Depends(require_auditor),
    ):
        return {
            "record_id": record_id,
            "history": request.app.state.repository.get_record_history(record_id),
        }

    # ------------------------------------------------------------------
    # Sources registry (all start candidate; auditor-only approval; no runtime scraping)
    # ------------------------------------------------------------------

    @app.get("/sources/domains")
    def get_source_domains(user: AuthUser = Depends(get_current_user)):
        return load_domains_registry()

    @app.get("/sources")
    def list_sources(request: Request, user: AuthUser = Depends(get_current_user)):
        return {
            "sources": request.app.state.repository.list_sources(
                allow_fixtures=cfg.allow_fixtures
            )
        }

    @app.post("/sources/{source_id}/review")
    def review_source(
        source_id: str,
        payload: ReviewSourceRequest,
        request: Request,
        user: AuthUser = Depends(require_auditor),
    ):
        return request.app.state.repository.review_source(
            source_id=source_id,
            status=payload.status,
            approved_by=user.user_id,
            base_url=payload.base_url,
            licence=payload.licence,
            access_notes=payload.access_notes,
        )

    return app


app = create_app()
