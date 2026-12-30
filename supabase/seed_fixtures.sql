-- TEST DATA ONLY — OBVIOUSLY FICTIONAL FIXTURES (is_fixture = true)
-- Contains ZERO real historical facts, sources, URLs, or excerpts.
-- Blocked automatically when app.env = 'production'.

do $$
begin
  if coalesce(current_setting('app.env', true), 'development') = 'production' then
    raise exception 'Refusing to seed fictional fixtures in production (app.env=production).';
  end if;
end $$;

insert into public.records (
  site_id, language, record_ref, version, label,
  claim_text, claim_normalized, aliases,
  source_name, source_url, archive_ref, excerpt, licence,
  sha256, status, reviewer, last_reviewed, review_note, is_fixture
)
values
  (
    'tiruvannamalai', 'en', 'FIX-DOC-001', 1, 'documented',
    'The fictional Clocktower of Exampleton was completed in 1895.',
    'the fictional clocktower of exampleton was completed in 1895',
    array[
      'exampleton fictional clocktower finished in 1895',
      'fictional clocktower of exampleton was built in 1895'
    ],
    'Fictional Test Registry (TEST DATA ONLY)',
    'https://example.invalid/records/fix-doc-001',
    'TEST-ARCHIVE/FIX-DOC-001',
    'TEST DATA: According to fictional ledger entry 1, the fictional Clocktower of Exampleton was completed in 1895 with 3 bronze bells.',
    'CC0-1.0 (TEST DATA)',
    'cfda4c09b50d4e05b019243ffa3db4fc68405a0f0d2f15ab058b8dece53dda18',
    'reviewed', 'test-auditor-fixture', '2026-01-15T00:00:00Z'::timestamptz,
    'TEST DATA fixture seed for development only.',
    true
  ),
  (
    'tiruvannamalai', 'en', 'FIX-TRAD-001', 1, 'local_tradition',
    'A fictional golden bell beneath Exampleton hill chimes at midnight during rain.',
    'a fictional golden bell beneath exampleton hill chimes at midnight during rain',
    array[
      'fictional golden bell rings under exampleton hill in rain'
    ],
    'Fictional Oral Notes (TEST DATA ONLY)',
    'https://example.invalid/records/fix-trad-001',
    'TEST-ARCHIVE/FIX-TRAD-001',
    'TEST DATA: Local storytellers in this fictional fixture recount that a fictional golden bell beneath Exampleton hill chimes at midnight during rain.',
    'CC0-1.0 (TEST DATA)',
    '9cc76857ecbaa3b304ad5d07b3a8e981cd452df5b60323bd771d9749da75eb3b',
    'reviewed', 'test-auditor-fixture', '2026-01-15T00:00:00Z'::timestamptz,
    'TEST DATA fixture seed for development only.',
    true
  ),
  (
    'tiruvannamalai', 'en', 'FIX-CONF-001', 1, 'conflicts_with_record',
    'The fictional East Pavilion opened in 1920.',
    'the fictional east pavilion opened in 1920',
    array[
      'fictional east pavilion was inaugurated in 1920'
    ],
    'Fictional Test Registry (TEST DATA ONLY)',
    'https://example.invalid/records/fix-conf-001',
    'TEST-ARCHIVE/FIX-CONF-001',
    'TEST DATA: Fictional ledger entry 9 records that the fictional East Pavilion opened in 1904, not 1920.',
    'CC0-1.0 (TEST DATA)',
    '096157101dc9f24ce2c9aee73eb84b3742f64593b1e7ac70e559589d8e2f8093',
    'reviewed', 'test-auditor-fixture', '2026-01-15T00:00:00Z'::timestamptz,
    'TEST DATA fixture seed for development only.',
    true
  )
on conflict (site_id, language, record_ref, version) do nothing;
