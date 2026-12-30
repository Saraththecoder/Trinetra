-- Shareable public script links (visitors open by exact unguessable token, no sign-in)
alter table public.scripts
  add column if not exists share_token text unique,
  add column if not exists shared_at timestamptz;

create index if not exists scripts_share_token_idx
  on public.scripts (share_token)
  where share_token is not null;
