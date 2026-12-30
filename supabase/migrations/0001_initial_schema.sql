-- Trinetra initial schema (Supabase / Postgres)
-- Covers: sites, user_roles, records, record_history, import_batches, scripts, script_claims
-- Plus: FTS generated column + GIN index, strict citation constraints, append-only history, RLS.
-- No historical facts are seeded here. Only the pilot site identifier is registered.

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- Helper functions for RLS (SECURITY DEFINER with empty search_path)
-- ---------------------------------------------------------------------------

create or replace function public.current_user_role()
returns text
language sql
stable
security definer
set search_path = ''
as $$
  select ur.role
  from public.user_roles ur
  where ur.user_id = auth.uid()
  limit 1;
$$;

create or replace function public.is_auditor()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(public.current_user_role() = 'auditor', false);
$$;

create or replace function public.immutable_array_to_string(arr text[], sep text)
returns text
language sql
immutable
as $$
  select array_to_string(coalesce(arr, '{}'::text[]), sep);
$$;

create or replace function public.fixtures_allowed()
returns boolean
language sql
stable
as $$
  select coalesce(current_setting('app.env', true), 'development') <> 'production';
$$;

-- Updated-at trigger helper
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- ---------------------------------------------------------------------------
-- 1. Sites (pilot: tiruvannamalai; supports additional sites & languages)
-- ---------------------------------------------------------------------------

create table public.sites (
  site_id text primary key check (site_id ~ '^[a-z0-9][a-z0-9_-]{1,63}$'),
  name text not null check (char_length(btrim(name)) > 0),
  default_language text not null default 'en' check (default_language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  active boolean not null default true,
  created_at timestamptz not null default now()
);

-- Identifier only; no historical claims.
insert into public.sites (site_id, name, default_language)
values ('tiruvannamalai', 'Tiruvannamalai (Pilot)', 'en')
on conflict (site_id) do nothing;

-- ---------------------------------------------------------------------------
-- 2. User roles (managed by service role / admin SQL only; users cannot self-promote)
-- ---------------------------------------------------------------------------

create table public.user_roles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  role text not null check (role in ('guide', 'auditor')),
  site_id text references public.sites(site_id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger user_roles_updated_at
  before update on public.user_roles
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Import batches (CSV imports for auditability)
-- ---------------------------------------------------------------------------

create table public.import_batches (
  id uuid primary key default gen_random_uuid(),
  site_id text not null references public.sites(site_id),
  language text not null default 'en' check (language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  filename text not null check (char_length(btrim(filename)) > 0),
  file_sha256 text not null check (file_sha256 ~ '^[0-9a-f]{64}$'),
  manifest_verified boolean not null default false,
  row_count integer not null check (row_count >= 0),
  accepted_count integer not null check (accepted_count >= 0),
  rejected_count integer not null check (rejected_count >= 0),
  errors jsonb not null default '[]'::jsonb,
  is_fixture boolean not null default false,
  imported_by uuid references auth.users(id),
  created_at timestamptz not null default now(),
  constraint import_batch_counts check (accepted_count + rejected_count = row_count)
);

-- ---------------------------------------------------------------------------
-- 4. Records (authoritative source-backed claims & oral tradition accounts)
-- ---------------------------------------------------------------------------

create table public.records (
  id uuid primary key default gen_random_uuid(),
  site_id text not null references public.sites(site_id),
  language text not null default 'en' check (language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  record_ref text not null check (char_length(btrim(record_ref)) > 0),
  version integer not null default 1 check (version >= 1),

  -- Only the 3 record-backed labels exist here; 'unverified' is the fallback when no record matches.
  label text not null check (label in ('documented', 'local_tradition', 'conflicts_with_record')),

  claim_text text not null check (char_length(btrim(claim_text)) > 0),
  claim_normalized text not null check (char_length(btrim(claim_normalized)) > 0),
  aliases text[] not null default '{}'::text[],

  -- Citation fields required by Rule 7
  source_name text not null check (char_length(btrim(source_name)) > 0),
  source_url text,
  archive_ref text,
  excerpt text not null check (char_length(btrim(excerpt)) > 0),
  licence text not null check (char_length(btrim(licence)) > 0),

  -- Integrity & review metadata
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  status text not null default 'draft' check (status in ('draft', 'reviewed', 'superseded', 'rejected')),
  reviewer text,
  reviewed_by uuid references auth.users(id),
  last_reviewed timestamptz,
  review_note text,

  -- Data honesty guard
  is_fixture boolean not null default false,

  import_batch_id uuid references public.import_batches(id),
  imported_by uuid references auth.users(id),
  superseded_by uuid references public.records(id),

  -- Full-text search index (weighted: claim > aliases > excerpt > source_name)
  search_tsv tsvector generated always as (
    setweight(to_tsvector('english', coalesce(claim_text, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(public.immutable_array_to_string(aliases, ' '), '')), 'A') ||
    setweight(to_tsvector('english', coalesce(excerpt, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(source_name, '')), 'C')
  ) stored,

  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),

  constraint records_unique_ref_version unique (site_id, language, record_ref, version),
  constraint records_source_locator_required check (
    nullif(btrim(coalesce(source_url, '')), '') is not null
    or nullif(btrim(coalesce(archive_ref, '')), '') is not null
  ),
  constraint records_reviewed_metadata_required check (
    status <> 'reviewed'
    or (
      nullif(btrim(coalesce(reviewer, '')), '') is not null
      and last_reviewed is not null
    )
  )
);

create index records_site_lang_status_idx on public.records (site_id, language, status);
create index records_claim_norm_idx on public.records (site_id, language, claim_normalized) where status = 'reviewed';
create index records_search_tsv_idx on public.records using gin (search_tsv);
create index records_is_fixture_idx on public.records (is_fixture) where is_fixture = true;

create trigger records_updated_at
  before update on public.records
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 5. Record history (append-only audit trail)
-- ---------------------------------------------------------------------------

create table public.record_history (
  id uuid primary key default gen_random_uuid(),
  record_id uuid not null references public.records(id),
  site_id text not null references public.sites(site_id),
  record_ref text not null,
  action text not null check (action in ('created', 'updated', 'reviewed', 'rejected', 'superseded')),
  actor_id uuid references auth.users(id),
  before_state jsonb,
  after_state jsonb not null,
  note text,
  created_at timestamptz not null default now()
);

create index record_history_record_idx on public.record_history (record_id, created_at desc);
create index record_history_site_ref_idx on public.record_history (site_id, record_ref, created_at desc);

create or replace function public.log_record_history()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_action text;
begin
  if tg_op = 'INSERT' then
    v_action := 'created';
    insert into public.record_history (record_id, site_id, record_ref, action, actor_id, before_state, after_state, note)
    values (new.id, new.site_id, new.record_ref, v_action, coalesce(auth.uid(), new.imported_by), null, to_jsonb(new), new.review_note);
    return new;
  end if;

  if new.status is distinct from old.status then
    v_action := case new.status
      when 'reviewed' then 'reviewed'
      when 'rejected' then 'rejected'
      when 'superseded' then 'superseded'
      else 'updated'
    end;
  else
    v_action := 'updated';
  end if;

  insert into public.record_history (record_id, site_id, record_ref, action, actor_id, before_state, after_state, note)
  values (new.id, new.site_id, new.record_ref, v_action, coalesce(auth.uid(), new.reviewed_by), to_jsonb(old), to_jsonb(new), new.review_note);
  return new;
end;
$$;

create trigger records_audit_history
  after insert or update on public.records
  for each row execute function public.log_record_history();

-- Prevent mutation/deletion of history rows
create or replace function public.prevent_history_mutation()
returns trigger
language plpgsql
as $$
begin
  raise exception 'record_history is append-only';
end;
$$;

create trigger record_history_immutable
  before update or delete on public.record_history
  for each row execute function public.prevent_history_mutation();

-- ---------------------------------------------------------------------------
-- 6. Scripts & per-claim verdicts
-- ---------------------------------------------------------------------------

create table public.scripts (
  id uuid primary key default gen_random_uuid(),
  site_id text not null references public.sites(site_id),
  language text not null default 'en' check (language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  title text not null default 'Untitled script' check (char_length(title) <= 200),
  raw_script text not null check (char_length(raw_script) between 1 and 20000),
  status text not null default 'draft' check (status in ('draft', 'approved')),
  has_fixture_evidence boolean not null default false,
  created_by uuid references auth.users(id),
  approved_by uuid references auth.users(id),
  approved_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index scripts_created_by_idx on public.scripts (created_by, created_at desc);
create index scripts_site_lang_idx on public.scripts (site_id, language, status);

create trigger scripts_updated_at
  before update on public.scripts
  for each row execute function public.set_updated_at();

create table public.script_claims (
  id uuid primary key default gen_random_uuid(),
  script_id uuid not null references public.scripts(id) on delete cascade,
  sentence_index integer not null check (sentence_index >= 0),
  sentence_text text not null,
  claim_index integer not null check (claim_index >= 0),
  claim_text text not null,
  claim_normalized text not null,

  label text not null default 'unverified' check (
    label in ('documented', 'local_tradition', 'conflicts_with_record', 'unverified')
  ),
  match_method text not null default 'none' check (
    match_method in ('exact', 'alias', 'llm_entailment', 'mismatch', 'none')
  ),
  verdict_status text not null default 'deterministic' check (
    verdict_status in ('deterministic', 'suggested', 'approved', 'rejected')
  ),

  record_id uuid references public.records(id),
  -- Rule 7 citation payload (must be populated whenever label <> 'unverified')
  citation jsonb,
  near_matches jsonb not null default '[]'::jsonb,
  mismatches jsonb not null default '[]'::jsonb,
  quoted_evidence text,

  -- Rule 8 fixed-template rewrite + guide-editable text
  rewrite_template text,
  rewrite_text text,

  reviewed_by uuid references auth.users(id),
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),

  constraint script_claims_unique_pos unique (script_id, sentence_index, claim_index),
  constraint script_claims_citation_required check (
    label = 'unverified'
    or (
      citation is not null
      and jsonb_typeof(citation) = 'object'
      and nullif(btrim(coalesce(citation->>'source_name', '')), '') is not null
      and (
        nullif(btrim(coalesce(citation->>'source_url', '')), '') is not null
        or nullif(btrim(coalesce(citation->>'archive_ref', '')), '') is not null
      )
      and nullif(btrim(coalesce(citation->>'record_ref', '')), '') is not null
      and nullif(btrim(coalesce(citation->>'excerpt', '')), '') is not null
      and nullif(btrim(coalesce(citation->>'last_reviewed', '')), '') is not null
      and coalesce(citation->>'sha256', '') ~ '^[0-9a-f]{64}$'
    )
  )
);

create index script_claims_script_idx on public.script_claims (script_id, sentence_index, claim_index);

create or replace function public.enforce_script_claim_review_role()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  -- Only auditors may approve/reject an LLM entailment suggestion.
  if old.match_method = 'llm_entailment'
     and new.verdict_status is distinct from old.verdict_status
     and new.verdict_status in ('approved', 'rejected')
     and not public.is_auditor()
     and current_user not in ('service_role', 'postgres') then
    raise exception 'only auditors may approve or reject LLM suggestions';
  end if;
  return new;
end;
$$;

create trigger script_claims_review_role_guard
  before update on public.script_claims
  for each row execute function public.enforce_script_claim_review_role();

create trigger script_claims_updated_at
  before update on public.script_claims
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 7. Row-Level Security (RLS)
-- ---------------------------------------------------------------------------

alter table public.sites enable row level security;
alter table public.user_roles enable row level security;
alter table public.import_batches enable row level security;
alter table public.records enable row level security;
alter table public.record_history enable row level security;
alter table public.scripts enable row level security;
alter table public.script_claims enable row level security;

-- sites: any authenticated user can read
create policy sites_read on public.sites
  for select to authenticated
  using (true);

-- user_roles: users read only their own role; auditors may read roles
create policy user_roles_read_own on public.user_roles
  for select to authenticated
  using (user_id = auth.uid() or public.is_auditor());

-- import_batches: auditors only
create policy import_batches_auditor_read on public.import_batches
  for select to authenticated
  using (public.is_auditor() and (not is_fixture or public.fixtures_allowed()));

create policy import_batches_auditor_insert on public.import_batches
  for insert to authenticated
  with check (public.is_auditor() and imported_by = auth.uid() and (not is_fixture or public.fixtures_allowed()));

-- records:
-- guides see only reviewed records (and never fixtures when app.env=production)
-- auditors see all records (and never fixtures when app.env=production)
create policy records_read on public.records
  for select to authenticated
  using (
    (not is_fixture or public.fixtures_allowed())
    and (
      public.is_auditor()
      or status = 'reviewed'
    )
  );

-- Only auditors may insert draft records (cannot bypass review via client JWT)
create policy records_auditor_insert on public.records
  for insert to authenticated
  with check (
    public.is_auditor()
    and status = 'draft'
    and (not is_fixture or public.fixtures_allowed())
  );

-- Only auditors may update/review/approve/reject/supersede records
create policy records_auditor_update on public.records
  for update to authenticated
  using (public.is_auditor() and (not is_fixture or public.fixtures_allowed()))
  with check (public.is_auditor() and (not is_fixture or public.fixtures_allowed()));

-- record_history: auditors read all; immutable via trigger
create policy record_history_auditor_read on public.record_history
  for select to authenticated
  using (public.is_auditor());

-- scripts: owner or auditor
create policy scripts_read on public.scripts
  for select to authenticated
  using (created_by = auth.uid() or public.is_auditor());

create policy scripts_insert on public.scripts
  for insert to authenticated
  with check (created_by = auth.uid());

create policy scripts_update on public.scripts
  for update to authenticated
  using (created_by = auth.uid() or public.is_auditor())
  with check (created_by = auth.uid() or public.is_auditor());

create policy scripts_delete_own_draft on public.scripts
  for delete to authenticated
  using (created_by = auth.uid() and status = 'draft');

-- script_claims: follows parent script access
create policy script_claims_read on public.script_claims
  for select to authenticated
  using (
    exists (
      select 1 from public.scripts s
      where s.id = script_claims.script_id
        and (s.created_by = auth.uid() or public.is_auditor())
    )
  );

create policy script_claims_insert on public.script_claims
  for insert to authenticated
  with check (
    exists (
      select 1 from public.scripts s
      where s.id = script_claims.script_id
        and (s.created_by = auth.uid() or public.is_auditor())
    )
  );

create policy script_claims_update on public.script_claims
  for update to authenticated
  using (
    exists (
      select 1 from public.scripts s
      where s.id = script_claims.script_id
        and (s.created_by = auth.uid() or public.is_auditor())
    )
  )
  with check (
    exists (
      select 1 from public.scripts s
      where s.id = script_claims.script_id
        and (s.created_by = auth.uid() or public.is_auditor())
    )
  );

-- ---------------------------------------------------------------------------
-- 8. Candidate retrieval helper (Full-Text Search, site-scoped)
-- ---------------------------------------------------------------------------

create or replace function public.search_reviewed_records(
  p_site_id text,
  p_language text,
  p_query text,
  p_limit integer default 10,
  p_allow_fixtures boolean default false
)
returns table (
  id uuid,
  site_id text,
  language text,
  record_ref text,
  version integer,
  label text,
  claim_text text,
  claim_normalized text,
  aliases text[],
  source_name text,
  source_url text,
  archive_ref text,
  excerpt text,
  licence text,
  sha256 text,
  reviewer text,
  last_reviewed timestamptz,
  is_fixture boolean,
  rank real
)
language sql
stable
as $$
  with q as (
    select websearch_to_tsquery('english', coalesce(p_query, '')) as tsq
  )
  select
    r.id, r.site_id, r.language, r.record_ref, r.version,
    r.label, r.claim_text, r.claim_normalized, r.aliases,
    r.source_name, r.source_url, r.archive_ref, r.excerpt, r.licence,
    r.sha256, r.reviewer, r.last_reviewed, r.is_fixture,
    ts_rank_cd(r.search_tsv, q.tsq) as rank
  from public.records r, q
  where r.site_id = p_site_id
    and r.language = p_language
    and r.status = 'reviewed'
    and (not r.is_fixture or (p_allow_fixtures and public.fixtures_allowed()))
    and (q.tsq = ''::tsquery or r.search_tsv @@ q.tsq)
  order by rank desc, r.last_reviewed desc
  limit least(greatest(coalesce(p_limit, 10), 1), 50);
$$;
