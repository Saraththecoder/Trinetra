-- Persistent expiring cache table for visitor/guide verdicts (Supabase / Postgres)
-- Server/service_role only; public clients cannot forge cached verdicts.

create table if not exists public.verdict_cache (
  cache_key text primary key check (cache_key ~ '^[0-9a-f]{64}$'),
  payload jsonb not null,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);

create index if not exists verdict_cache_expires_idx
  on public.verdict_cache (expires_at);

alter table public.verdict_cache enable row level security;

-- No anon/authenticated policies: backend service role manages cache reads/writes/expiry.
