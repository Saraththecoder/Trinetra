"""Postgres repository backed by Supabase database via psycopg (parameterized SQL)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

import psycopg
from psycopg.rows import dict_row

from .engine.models import RecordInput, ScriptCheckResult
from .engine.verdict import sentence_summary
from .errors import AppError


def _row_to_record_input(row: dict[str, Any]) -> RecordInput:
    last_rev = row.get("last_reviewed")
    last_rev_str = last_rev.isoformat() if isinstance(last_rev, datetime) else (str(last_rev) if last_rev else None)
    return RecordInput(
        id=str(row["id"]),
        site_id=row["site_id"],
        language=row["language"],
        record_ref=row["record_ref"],
        version=int(row["version"]),
        label=row["label"],
        claim_text=row["claim_text"],
        aliases=tuple(row.get("aliases") or ()),
        source_name=row["source_name"],
        source_url=row.get("source_url"),
        archive_ref=row.get("archive_ref"),
        excerpt=row["excerpt"],
        licence=row["licence"],
        reviewer=row.get("reviewer"),
        last_reviewed=last_rev_str,
        sha256=row["sha256"],
        status=row["status"],
        is_fixture=bool(row.get("is_fixture", False)),
        domain=row.get("domain") or "archives_history",
        source_status=row.get("source_status") or "candidate",
    )


def _serialize_dt(val: Any) -> Any:
    return val.isoformat() if isinstance(val, datetime) else val


def _serialize_record(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["id"] = str(out["id"])
    for key in ("reviewed_by", "imported_by", "import_batch_id", "superseded_by"):
        if out.get(key) is not None:
            out[key] = str(out[key])
    for key in ("last_reviewed", "created_at", "updated_at"):
        out[key] = _serialize_dt(out.get(key))
    out.pop("search_tsv", None)
    return out


class PostgresRepository:
    def __init__(self, database_url: str, app_env: str) -> None:
        self.database_url = database_url
        self.app_env = app_env

    def _connect(self):
        if not self.database_url:
            raise AppError(503, "DB_NOT_CONFIGURED", "DATABASE_URL is not configured.")
        conn = psycopg.connect(self.database_url, row_factory=dict_row, connect_timeout=5)
        with conn.cursor() as cur:
            cur.execute("select set_config('app.env', %s, false)", (self.app_env,))
        return conn

    def ping(self) -> bool:
        if not self.database_url:
            return False
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select 1")
            return cur.fetchone() is not None

    def get_user_role(self, user_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "select role, site_id from public.user_roles where user_id = %s",
                (user_id,),
            )
            return cur.fetchone()

    def load_reviewed_records(
        self,
        site_id: str,
        language: str,
        allow_fixtures: bool,
    ) -> list[RecordInput]:
        # ponytail: loads all reviewed records for the site/language (fast for hundreds-low thousands);
        # switch to per-claim search_reviewed_records() FTS calls once a site exceeds ~5k records.
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                select r.id, r.site_id, r.language, r.record_ref, r.version, r.label,
                       r.claim_text, r.aliases, r.source_name, r.source_url, r.archive_ref,
                       r.excerpt, r.licence, r.reviewer, r.last_reviewed, r.sha256,
                       r.status, r.is_fixture, r.domain,
                       coalesce(s.status, 'candidate') as source_status
                from public.records r
                left join public.sources s
                  on (r.source_id = s.id or (r.source_id is null and r.source_name = s.source_name))
                where r.site_id = %s
                  and r.language = %s
                  and r.status = 'reviewed'
                  and (%s or r.is_fixture = false)
                order by r.last_reviewed desc nulls last
                """,
                (site_id, language, allow_fixtures),
            )
            return [_row_to_record_input(r) for r in cur.fetchall()]

    def list_sources(self, *, allow_fixtures: bool) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                select s.id, s.domain, s.source_name, s.base_url, s.access_notes,
                       s.licence, s.status, s.approved_by, s.approved_at,
                       s.created_at, s.updated_at,
                       count(r.id) filter (
                         where (%s or r.is_fixture = false)
                       ) as record_count
                from public.sources s
                left join public.records r
                  on (r.source_id = s.id or (r.source_id is null and r.source_name = s.source_name))
                group by s.id
                order by s.domain, s.source_name
                """,
                (allow_fixtures,),
            )
            out = []
            for row in cur.fetchall():
                item = dict(row)
                item["id"] = str(item["id"])
                if item.get("approved_by") is not None:
                    item["approved_by"] = str(item["approved_by"])
                for k in ("approved_at", "created_at", "updated_at"):
                    item[k] = _serialize_dt(item.get(k))
                item["record_count"] = int(item.get("record_count") or 0)
                out.append(item)
            return out

    def review_source(
        self,
        *,
        source_id: str,
        status: str,
        approved_by: str,
        base_url: Optional[str],
        licence: Optional[str],
        access_notes: Optional[str],
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select * from public.sources where id = %s", (source_id,))
            existing = cur.fetchone()
            if not existing:
                raise AppError(404, "NOT_FOUND", "Source not found.")
            cur.execute(
                """
                update public.sources
                set status = %s,
                    base_url = coalesce(%s, base_url),
                    licence = coalesce(%s, licence),
                    access_notes = coalesce(%s, access_notes),
                    approved_by = %s,
                    approved_at = %s
                where id = %s
                returning *
                """,
                (
                    status,
                    base_url,
                    licence,
                    access_notes,
                    approved_by if status == "approved" else None,
                    now if status == "approved" else None,
                    source_id,
                ),
            )
            row = dict(cur.fetchone())
            conn.commit()
            row["id"] = str(row["id"])
            if row.get("approved_by") is not None:
                row["approved_by"] = str(row["approved_by"])
            for k in ("approved_at", "created_at", "updated_at"):
                row[k] = _serialize_dt(row.get(k))
            return row

    def list_records(
        self,
        *,
        site_id: Optional[str],
        language: Optional[str],
        status: Optional[str],
        allow_fixtures: bool,
        is_auditor: bool,
    ) -> list[dict[str, Any]]:
        clauses = ["(%s or is_fixture = false)"]
        params: list[Any] = [allow_fixtures]
        if site_id:
            clauses.append("site_id = %s")
            params.append(site_id)
        if language:
            clauses.append("language = %s")
            params.append(language)
        if not is_auditor:
            clauses.append("status = 'reviewed'")
        elif status:
            clauses.append("status = %s")
            params.append(status)

        where_sql = " and ".join(clauses)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                f"select * from public.records where {where_sql} order by updated_at desc limit 500",
                params,
            )
            return [_serialize_record(r) for r in cur.fetchall()]

    def create_import_batch_and_records(
        self,
        *,
        site_id: str,
        language: str,
        filename: str,
        file_sha256: str,
        manifest_verified: bool,
        row_count: int,
        accepted_rows: list[dict[str, Any]],
        errors: list[dict[str, Any]],
        is_fixture: bool,
        imported_by: str,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                insert into public.import_batches (
                  site_id, language, filename, file_sha256, manifest_verified,
                  row_count, accepted_count, rejected_count, errors, is_fixture, imported_by
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                returning id, created_at
                """,
                (
                    site_id,
                    language,
                    filename,
                    file_sha256,
                    manifest_verified,
                    row_count,
                    len(accepted_rows),
                    row_count - len(accepted_rows),
                    json.dumps(errors),
                    is_fixture,
                    imported_by,
                ),
            )
            batch_row = cur.fetchone()
            batch_id = str(batch_row["id"])
            created_ids: list[str] = []

            for r in accepted_rows:
                cur.execute(
                    """
                    insert into public.records (
                      site_id, language, record_ref, version, label,
                      claim_text, claim_normalized, aliases,
                      source_name, source_url, archive_ref, excerpt, licence,
                      sha256, status, reviewer, is_fixture, import_batch_id, imported_by
                    )
                    values (
                      %s, %s, %s,
                      coalesce((select max(version) + 1 from public.records where site_id = %s and language = %s and record_ref = %s), 1),
                      %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'draft', %s, %s, %s, %s
                    )
                    returning id
                    """,
                    (
                        r["site_id"],
                        r["language"],
                        r["record_ref"],
                        r["site_id"],
                        r["language"],
                        r["record_ref"],
                        r["label"],
                        r["claim_text"],
                        r["claim_normalized"],
                        r["aliases"],
                        r["source_name"],
                        r["source_url"],
                        r["archive_ref"],
                        r["excerpt"],
                        r["licence"],
                        r["sha256"],
                        r.get("reviewer"),
                        r["is_fixture"],
                        batch_id,
                        imported_by,
                    ),
                )
                created_ids.append(str(cur.fetchone()["id"]))
            conn.commit()
            return {
                "batch_id": batch_id,
                "manifest_verified": manifest_verified,
                "file_sha256": file_sha256,
                "row_count": row_count,
                "accepted_count": len(created_ids),
                "rejected_count": row_count - len(created_ids),
                "record_ids": created_ids,
                "errors": errors,
            }

    def review_record(
        self,
        *,
        record_id: str,
        action: str,
        reviewer: str,
        reviewed_by: str,
        note: Optional[str],
        superseded_by: Optional[str],
        allow_fixtures: bool,
    ) -> dict[str, Any]:
        status_map = {
            "approve": "reviewed",
            "reject": "rejected",
            "supersede": "superseded",
        }
        new_status = status_map[action]
        now = datetime.now(timezone.utc)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select is_fixture from public.records where id = %s", (record_id,))
            existing = cur.fetchone()
            if not existing:
                raise AppError(404, "NOT_FOUND", "Record not found.")
            if existing["is_fixture"] and not allow_fixtures:
                raise AppError(403, "FIXTURE_BLOCKED", "Fixture records are blocked in production.")
            cur.execute(
                """
                update public.records
                set status = %s,
                    reviewer = %s,
                    reviewed_by = %s,
                    last_reviewed = %s,
                    review_note = %s,
                    superseded_by = %s
                where id = %s
                returning *
                """,
                (new_status, reviewer, reviewed_by, now, note, superseded_by, record_id),
            )
            row = cur.fetchone()
            conn.commit()
            return _serialize_record(row)

    def get_record_history(self, record_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                select id, record_id, site_id, record_ref, action, actor_id,
                       before_state, after_state, note, created_at
                from public.record_history
                where record_id = %s
                order by created_at desc
                """,
                (record_id,),
            )
            rows = []
            for r in cur.fetchall():
                item = dict(r)
                item["id"] = str(item["id"])
                item["record_id"] = str(item["record_id"])
                if item.get("actor_id") is not None:
                    item["actor_id"] = str(item["actor_id"])
                item["created_at"] = _serialize_dt(item.get("created_at"))
                rows.append(item)
            return rows

    def save_script_check(
        self,
        *,
        user_id: str,
        title: str,
        raw_script: str,
        result: ScriptCheckResult,
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                insert into public.scripts (
                  site_id, language, title, raw_script, status, has_fixture_evidence, created_by
                )
                values (%s, %s, %s, %s, 'draft', %s, %s)
                returning id, created_at, updated_at
                """,
                (
                    result.site_id,
                    result.language,
                    title,
                    raw_script,
                    result.has_fixture_evidence,
                    user_id,
                ),
            )
            s_row = cur.fetchone()
            script_id = str(s_row["id"])

            sentences_payload: list[dict[str, Any]] = []
            for sent in result.sentences:
                claims_payload: list[dict[str, Any]] = []
                for c in sent.claims:
                    cur.execute(
                        """
                        insert into public.script_claims (
                          script_id, sentence_index, sentence_text, claim_index,
                          claim_text, claim_normalized, label, match_method,
                          verdict_status, record_id, citation, near_matches,
                          mismatches, quoted_evidence, rewrite_template, rewrite_text
                        )
                        values (
                          %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                          %s::jsonb, %s::jsonb, %s::jsonb, %s, %s, %s
                        )
                        returning id
                        """,
                        (
                            script_id,
                            c.sentence_index,
                            c.sentence_text,
                            c.claim_index,
                            c.claim_text,
                            c.claim_normalized,
                            c.label,
                            c.match_method,
                            c.verdict_status,
                            c.record_id,
                            json.dumps(c.citation) if c.citation is not None else None,
                            json.dumps(c.near_matches),
                            json.dumps(c.mismatches),
                            c.quoted_evidence,
                            c.rewrite_template,
                            c.rewrite_text,
                        ),
                    )
                    cid = str(cur.fetchone()["id"])
                    claims_payload.append(
                        {
                            "id": cid,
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
                sentences_payload.append(
                    {
                        "sentence_index": sent.sentence_index,
                        "sentence_text": sent.sentence_text,
                        "summary_label": sent.summary_label,
                        "claims": claims_payload,
                    }
                )
            conn.commit()
            return {
                "id": script_id,
                "site_id": result.site_id,
                "language": result.language,
                "title": title,
                "raw_script": raw_script,
                "status": "draft",
                "has_fixture_evidence": result.has_fixture_evidence,
                "test_data": result.has_fixture_evidence,
                "live_llm_enabled": result.live_llm_enabled,
                "created_by": user_id,
                "approved_by": None,
                "approved_at": None,
                "created_at": _serialize_dt(s_row["created_at"]),
                "updated_at": _serialize_dt(s_row["updated_at"]),
                "sentences": sentences_payload,
            }

    def list_scripts(self, *, user_id: str, is_auditor: bool) -> list[dict[str, Any]]:
        with self._connect() as conn, conn.cursor() as cur:
            if is_auditor:
                cur.execute(
                    "select id, site_id, language, title, status, has_fixture_evidence, created_by, approved_at, created_at, updated_at from public.scripts order by updated_at desc limit 100"
                )
            else:
                cur.execute(
                    "select id, site_id, language, title, status, has_fixture_evidence, created_by, approved_at, created_at, updated_at from public.scripts where created_by = %s order by updated_at desc limit 100",
                    (user_id,),
                )
            out = []
            for r in cur.fetchall():
                item = dict(r)
                item["id"] = str(item["id"])
                item["created_by"] = str(item["created_by"]) if item.get("created_by") else None
                item["test_data"] = bool(item.get("has_fixture_evidence"))
                for k in ("approved_at", "created_at", "updated_at"):
                    item[k] = _serialize_dt(item.get(k))
                out.append(item)
            return out

    def get_script(self, script_id: str, *, user_id: str, is_auditor: bool) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select * from public.scripts where id = %s", (script_id,))
            script = cur.fetchone()
            if not script:
                raise AppError(404, "NOT_FOUND", "Script not found.")
            owner = str(script["created_by"]) if script.get("created_by") else None
            if not is_auditor and owner != user_id:
                raise AppError(403, "FORBIDDEN", "You do not have access to this script.")

            cur.execute(
                "select * from public.script_claims where script_id = %s order by sentence_index, claim_index",
                (script_id,),
            )
            grouped: dict[int, list[dict[str, Any]]] = {}
            sent_texts: dict[int, str] = {}
            for c in cur.fetchall():
                item = dict(c)
                item["id"] = str(item["id"])
                item["script_id"] = str(item["script_id"])
                if item.get("record_id") is not None:
                    item["record_id"] = str(item["record_id"])
                if item.get("reviewed_by") is not None:
                    item["reviewed_by"] = str(item["reviewed_by"])
                for k in ("reviewed_at", "created_at", "updated_at"):
                    item[k] = _serialize_dt(item.get(k))
                s_idx = item["sentence_index"]
                sent_texts[s_idx] = item["sentence_text"]
                grouped.setdefault(s_idx, []).append(item)

            sentences = [
                {
                    "sentence_index": s_idx,
                    "sentence_text": sent_texts[s_idx],
                    "summary_label": sentence_summary([x["label"] for x in grouped[s_idx]]),
                    "claims": grouped[s_idx],
                }
                for s_idx in sorted(grouped)
            ]
            return {
                "id": str(script["id"]),
                "site_id": script["site_id"],
                "language": script["language"],
                "title": script["title"],
                "raw_script": script["raw_script"],
                "status": script["status"],
                "has_fixture_evidence": bool(script["has_fixture_evidence"]),
                "test_data": bool(script["has_fixture_evidence"]),
                "created_by": owner,
                "approved_by": str(script["approved_by"]) if script.get("approved_by") else None,
                "approved_at": _serialize_dt(script.get("approved_at")),
                "created_at": _serialize_dt(script.get("created_at")),
                "updated_at": _serialize_dt(script.get("updated_at")),
                "sentences": sentences,
            }

    def update_script_claim(
        self,
        *,
        script_id: str,
        claim_id: str,
        user_id: str,
        is_auditor: bool,
        rewrite_text: Optional[str],
        verdict_action: Optional[str],
    ) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select created_by from public.scripts where id = %s", (script_id,))
            script = cur.fetchone()
            if not script:
                raise AppError(404, "NOT_FOUND", "Script not found.")
            owner = str(script["created_by"]) if script.get("created_by") else None
            if not is_auditor and owner != user_id:
                raise AppError(403, "FORBIDDEN", "You do not have access to this script.")

            cur.execute(
                "select * from public.script_claims where id = %s and script_id = %s",
                (claim_id, script_id),
            )
            claim = cur.fetchone()
            if not claim:
                raise AppError(404, "NOT_FOUND", "Claim not found.")

            new_rewrite = rewrite_text if rewrite_text is not None else claim["rewrite_text"]
            new_status = claim["verdict_status"]
            new_label = claim["label"]
            new_citation = claim["citation"]
            reviewed_by = claim["reviewed_by"]
            reviewed_at = claim["reviewed_at"]

            if verdict_action is not None:
                if claim["match_method"] == "llm_entailment" and not is_auditor:
                    raise AppError(
                        403,
                        "FORBIDDEN",
                        "Only auditors may approve or reject LLM suggestions.",
                    )
                if verdict_action == "approve":
                    new_status = "approved"
                else:
                    new_status = "rejected"
                    if claim["match_method"] == "llm_entailment":
                        new_label = "unverified"
                        new_citation = None
                reviewed_by = user_id
                reviewed_at = datetime.now(timezone.utc)

            cur.execute(
                """
                update public.script_claims
                set rewrite_text = %s,
                    label = %s,
                    verdict_status = %s,
                    citation = %s::jsonb,
                    reviewed_by = %s,
                    reviewed_at = %s
                where id = %s
                returning *
                """,
                (
                    new_rewrite,
                    new_label,
                    new_status,
                    json.dumps(new_citation) if new_citation is not None else None,
                    reviewed_by,
                    reviewed_at,
                    claim_id,
                ),
            )
            updated = dict(cur.fetchone())
            conn.commit()
            updated["id"] = str(updated["id"])
            updated["script_id"] = str(updated["script_id"])
            if updated.get("record_id") is not None:
                updated["record_id"] = str(updated["record_id"])
            if updated.get("reviewed_by") is not None:
                updated["reviewed_by"] = str(updated["reviewed_by"])
            for k in ("reviewed_at", "created_at", "updated_at"):
                updated[k] = _serialize_dt(updated.get(k))
            return updated

    def approve_script(self, *, script_id: str, user_id: str, is_auditor: bool) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select created_by from public.scripts where id = %s", (script_id,))
            script = cur.fetchone()
            if not script:
                raise AppError(404, "NOT_FOUND", "Script not found.")
            owner = str(script["created_by"]) if script.get("created_by") else None
            if not is_auditor and owner != user_id:
                raise AppError(403, "FORBIDDEN", "You do not have access to this script.")

            cur.execute(
                "select count(*) as cnt from public.script_claims where script_id = %s and verdict_status = 'suggested'",
                (script_id,),
            )
            if cur.fetchone()["cnt"] > 0:
                raise AppError(
                    409,
                    "UNRESOLVED_SUGGESTIONS",
                    "An auditor must approve or reject all LLM suggestions before approving the script.",
                )

            cur.execute(
                """
                update public.scripts
                set status = 'approved', approved_by = %s, approved_at = %s
                where id = %s
                """,
                (user_id, datetime.now(timezone.utc), script_id),
            )
            conn.commit()
        return self.get_script(script_id, user_id=user_id, is_auditor=is_auditor)

    def create_share_token(self, *, script_id: str, user_id: str, is_auditor: bool, token: str) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("select created_by, share_token from public.scripts where id = %s", (script_id,))
            script = cur.fetchone()
            if not script:
                raise AppError(404, "NOT_FOUND", "Script not found.")
            owner = str(script["created_by"]) if script.get("created_by") else None
            if not is_auditor and owner != user_id:
                raise AppError(403, "FORBIDDEN", "You do not have access to this script.")
            share_token = script["share_token"] or token
            now = datetime.now(timezone.utc)
            cur.execute(
                "update public.scripts set share_token = %s, shared_at = coalesce(shared_at, %s) where id = %s",
                (share_token, now, script_id),
            )
            conn.commit()
            return {"script_id": script_id, "share_token": share_token, "share_path": f"/?share={share_token}"}

    def get_shared_script(self, share_token: str) -> dict[str, Any]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "select id, created_by from public.scripts where share_token = %s",
                (share_token,),
            )
            script = cur.fetchone()
            if not script:
                raise AppError(404, "NOT_FOUND", "Shared script not found.")
            return self.get_script(
                str(script["id"]),
                user_id=str(script["created_by"] or ""),
                is_auditor=True,
            )
