export type VerdictLabel =
  | "documented"
  | "local_tradition"
  | "conflicts_with_record"
  | "unverified";

export type SummaryLabel = VerdictLabel | "mixed";

export type UserRole = "guide" | "auditor";

export interface AuthMe {
  user_id: string;
  email: string | null;
  role: UserRole;
  site_id: string | null;
  app_env: string;
  fixtures_allowed: boolean;
  live_llm_enabled: boolean;
  live_search_enabled?: boolean;
}

export interface Citation {
  domain: CitationDomainId;
  source_name: string;
  source_url: string | null;
  archive_ref: string | null;
  record_ref: string;
  excerpt: string;
  last_reviewed: string;
  sha256: string;
  licence?: string;
  reviewer?: string | null;
  is_fixture?: boolean;
}

export interface NearMatch {
  record_id: string;
  record_ref: string;
  label: VerdictLabel;
  claim_text: string;
  source_name: string;
  score: number;
  mismatches: Mismatch[];
  is_fixture?: boolean;
}

export interface Mismatch {
  kind: "date" | "number" | "name";
  claim_value: string;
  record_values: string[];
}

export interface ClaimItem {
  id: string;
  sentence_index: number;
  claim_index: number;
  sentence_text: string;
  claim_text: string;
  claim_normalized: string;
  label: VerdictLabel;
  match_method: "exact" | "alias" | "llm_entailment" | "grounded_search" | "mismatch" | "none";
  verdict_status: "deterministic" | "suggested" | "approved" | "rejected";
  record_id: string | null;
  citation: Citation | null;
  near_matches: NearMatch[];
  mismatches: Mismatch[];
  quoted_evidence: string | null;
  rewrite_template: string;
  rewrite_text: string;
  detected_domain?: CitationDomainId;
  out_of_scope?: boolean;
  domain_reason?: string;
  site_search_query?: string | null;
}

export interface SentenceItem {
  sentence_index: number;
  sentence_text: string;
  summary_label: SummaryLabel;
  claims: ClaimItem[];
}

export interface ScriptSummary {
  id: string;
  site_id: string;
  language: string;
  title: string;
  status: "draft" | "approved";
  has_fixture_evidence: boolean;
  test_data: boolean;
  approved_at: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface ScriptDetail extends ScriptSummary {
  raw_script: string;
  created_by: string | null;
  approved_by: string | null;
  live_llm_enabled?: boolean;
  sentences: SentenceItem[];
}

export interface RecordItem {
  id: string;
  site_id: string;
  language: string;
  record_ref: string;
  version: number;
  label: Exclude<VerdictLabel, "unverified">;
  claim_text: string;
  aliases: string[];
  source_name: string;
  source_url: string | null;
  archive_ref: string | null;
  excerpt: string;
  licence: string;
  reviewer: string | null;
  last_reviewed: string | null;
  sha256: string;
  status: "draft" | "reviewed" | "superseded" | "rejected";
  is_fixture: boolean;
  review_note?: string | null;
  updated_at?: string;
}

export interface ImportResult {
  batch_id: string;
  manifest_verified: boolean;
  file_sha256: string;
  row_count: number;
  accepted_count: number;
  rejected_count: number;
  record_ids: string[];
  errors: { row: number; field: string; message: string }[];
}

export interface RecordHistoryEntry {
  id: string;
  record_id: string;
  record_ref: string;
  action: string;
  actor_id: string | null;
  note: string | null;
  created_at: string;
}

export type CitationDomainId =
  | "inscriptions_archaeology"
  | "archives_history"
  | "mythology_oral_tradition";

export interface DomainSource {
  name: string;
  url: string | null;
  allowed_hosts: string[];
  lookup_mode: string;
  notes?: string;
}

export interface CitationDomain {
  id: CitationDomainId;
  label: string;
  scope: string;
  default_record_label: Exclude<VerdictLabel, "unverified">;
  sources: DomainSource[];
}

export interface SourceRegistryItem {
  id: string;
  domain: CitationDomainId;
  source_name: string;
  base_url: string | null;
  access_notes: string;
  licence: string;
  status: "candidate" | "approved";
  approved_by: string | null;
  approved_at: string | null;
  record_count: number;
  is_fixture?: boolean;
}
