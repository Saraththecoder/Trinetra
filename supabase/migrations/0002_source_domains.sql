-- Add optional citation domain classification to records (backward-compatible)
-- Domains: inscriptions_archaeology, archives_history, mythology_oral_tradition

alter table public.records
  add column if not exists domain text
    check (
      domain is null
      or domain in ('inscriptions_archaeology', 'archives_history', 'mythology_oral_tradition')
    );

create index if not exists records_domain_idx
  on public.records (site_id, domain)
  where domain is not null;
