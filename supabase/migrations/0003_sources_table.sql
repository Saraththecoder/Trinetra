-- Sources registry table and strict source/domain rules
-- Rules enforced:
--   1. All seeded sources start as status='candidate'.
--   2. Only auditors approve sources (RLS + API).
--   3. Only approved sources can support a non-unverified label.
--   4. Every citation includes: domain, source_name, source_url or archive_ref, record_ref, excerpt, last_reviewed, sha256.
--   5. Records from mythology_oral_tradition can support local_tradition (or conflicts), NEVER documented.

create table if not exists public.sources (
  id uuid primary key default gen_random_uuid(),
  domain text not null check (
    domain in ('inscriptions_archaeology', 'archives_history', 'mythology_oral_tradition')
  ),
  source_name text not null check (char_length(btrim(source_name)) > 0),
  base_url text check (base_url is null or base_url ~ '^https?://'),
  access_notes text not null default '',
  licence text not null default 'Pending human verification',
  status text not null default 'candidate' check (status in ('candidate', 'approved')),
  approved_by uuid references auth.users(id),
  approved_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint sources_unique_domain_name unique (domain, source_name)
);

create trigger sources_updated_at
  before update on public.sources
  for each row execute function public.set_updated_at();

alter table public.sources enable row level security;

create policy sources_read on public.sources
  for select to authenticated
  using (true);

create policy sources_auditor_insert on public.sources
  for insert to authenticated
  with check (public.is_auditor() and status = 'candidate');

create policy sources_auditor_update on public.sources
  for update to authenticated
  using (public.is_auditor())
  with check (public.is_auditor());

-- Seed all 9 sources strictly as 'candidate' (URLs only where explicitly provided).
insert into public.sources (domain, source_name, base_url, access_notes, licence, status)
values
  (
    'inscriptions_archaeology',
    'Bharat SHRI (ASI)',
    'https://bharatshri.asi.gov.in/',
    'Epigraphy, dates, monument records. No runtime scraping; import verbatim excerpts via CSV.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'inscriptions_archaeology',
    'UNESCO World Heritage Centre',
    'https://whc.unesco.org/en/statesparties/in/',
    'Monument dossiers. No runtime scraping; import verbatim excerpts via CSV.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'inscriptions_archaeology',
    'Verified epigraphy/monument corpus (human-selected)',
    null,
    'Specific source to be chosen by a human auditor before approval.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'archives_history',
    'Abhilekh Patal (National Archives of India)',
    'https://abhilekh-patal.in/',
    'Gazetteers, archival records, historical context. Cite specific archive reference.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'archives_history',
    'Indian Culture Portal',
    'https://indianculture.gov.in/',
    'Archival records and historical context. Import verbatim excerpts via CSV.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'archives_history',
    'Internet Archive',
    'https://archive.org/',
    'Cite the specific item (/details/<id>) AND its original publication, not the website.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'mythology_oral_tradition',
    'Internet Sacred Text Archive',
    'https://sacred-texts.com/categories/hinduism',
    'Folklore and translations. Supports local_tradition only, NEVER documented.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'mythology_oral_tradition',
    'IGNCA archives and collections',
    'https://ignca.gov.in/archives/',
    'Folklore, oral accounts, audio-visual collections. Supports local_tradition only, NEVER documented.',
    'Pending human verification per item',
    'candidate'
  ),
  (
    'mythology_oral_tradition',
    'Verified ethnography/folklore library (human-selected)',
    null,
    'Specific source to be chosen by a human auditor. Supports local_tradition only, NEVER documented.',
    'Pending human verification per item',
    'candidate'
  )
on conflict (domain, source_name) do nothing;

-- Link records to sources registry and enforce domain/label rule in Postgres.
alter table public.records
  add column if not exists source_id uuid references public.sources(id);

alter table public.records
  drop constraint if exists records_mythology_not_documented;

alter table public.records
  add constraint records_mythology_not_documented check (
    not (domain = 'mythology_oral_tradition' and label = 'documented')
  );

-- Enforce domain presence in script_claims citation JSON for all non-unverified verdicts.
alter table public.script_claims
  drop constraint if exists script_claims_citation_required;

alter table public.script_claims
  add constraint script_claims_citation_required check (
    label = 'unverified'
    or (
      citation is not null
      and jsonb_typeof(citation) = 'object'
      and coalesce(citation->>'domain', '') in (
        'inscriptions_archaeology',
        'archives_history',
        'mythology_oral_tradition'
      )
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
  );
