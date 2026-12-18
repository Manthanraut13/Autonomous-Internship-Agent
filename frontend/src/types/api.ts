export type UserRole = 'user' | 'admin';
export type UserStatus = 'pending' | 'active' | 'paused' | 'banned';
export type ExperienceLevel = 'intern' | 'entry' | 'mid' | 'senior';
export type RemoteMode = 'remote' | 'hybrid' | 'onsite' | 'any';
export type DigestMode = 'morning' | 'evening' | 'both' | 'off';
export type MatchStatus =
  | 'new'
  | 'saved'
  | 'applied'
  | 'interviewing'
  | 'offer'
  | 'rejected'
  | 'archived';

export type SourceKind = 'ats_api' | 'jsonld' | 'aggregator_api' | 'feed';
export type SourceStatus = 'healthy' | 'degraded' | 'down';
export type CompanyStatus = 'pending' | 'verified' | 'broken' | 'unsupported' | 'rejected';

export interface MeResponse {
  id: string;
  email: string;
  name: string | null;
  role: UserRole;
  status: UserStatus;
  onboarding_step: number;
  has_profile: boolean;
  has_preferences: boolean;
  privacy_accepted_at?: string | null;
}

export interface InviteRedeemRequest {
  code: string;
}

export interface InviteRedeemResponse {
  status: UserStatus;
  invite_id?: string;
  already_active?: boolean;
}

export interface OnboardingStepRequest {
  onboarding_step: number;
}

export interface OnboardingStepResponse {
  onboarding_step: number;
}

export interface OnboardingCompleteRequest {
  accept_privacy?: boolean;
}

export interface OnboardingCompleteResponse {
  status: string;
  onboarding_step: number;
  privacy_accepted_at: string;
}

export type ProfileEntry = Record<string, unknown>;

export interface Profile {
  user_id: string;
  headline: string | null;
  skills: string[];
  education: ProfileEntry[];
  experience: ProfileEntry[];
  experience_level: ExperienceLevel;
  resume_hash: string | null;
  has_resume: boolean;
  profile_digest: string | null;
  updated_at: string | null;
}

export interface ProfileUpdateRequest {
  headline?: string | null;
  skills?: string[];
  education?: ProfileEntry[];
  experience?: ProfileEntry[];
  experience_level?: ExperienceLevel;
}

export interface ResumeUploadResponse extends Profile {
  llm_structured: boolean;
}

export interface Preferences {
  job_types: string[];
  target_roles: string[];
  fields: string[];
  include_keywords: string[];
  exclude_keywords: string[];
  exclude_companies: string[];
  locations: string[];
  remote_mode: RemoteMode;
  min_stipend: number | null;
  max_age_days: number;
  min_quick_score: number;
  enabled_sources: string[];
  watchlist_company_ids: string[];
  muted_company_ids: string[];
  digest_mode: DigestMode;
  updated_at: string | null;
}

export type PreferencesUpdateRequest = Partial<Omit<Preferences, 'updated_at'>>;

export interface SourceItem {
  key: string;
  display_name: string;
  kind: SourceKind | string;
  globally_enabled: boolean;
  status: SourceStatus | string;
  avg_yield: number;
  last_success_at: string | null;
  company_count: number;
}

export interface SourcesResponse {
  sources: SourceItem[];
  enabled_sources: string[];
}

export interface SourcesUpdateRequest {
  enabled_sources: string[];
}

export interface SourcesUpdateResponse {
  enabled_sources: string[];
}

export interface CompanyItem {
  id: string;
  name: string;
  domain: string | null;
  careers_url: string | null;
  ats_type: string | null;
  status: CompanyStatus | string;
  tags: string[] | Record<string, unknown>;
  last_job_count: number;
}

export interface CompaniesQueryParams {
  q?: string;
  status?: string;
  ats_type?: string;
  limit?: number;
  offset?: number;
}

export interface CompaniesResponse {
  items: CompanyItem[];
  total: number;
  watchlist_company_ids: string[];
  muted_company_ids: string[];
}

export interface WatchlistUpdateRequest {
  watchlist_company_ids: string[];
  muted_company_ids?: string[];
}

export interface WatchlistUpdateResponse {
  watchlist_company_ids: string[];
  muted_company_ids: string[];
}

export interface CompanySuggestRequest {
  name_or_url: string;
}

export interface CompanySuggestResponse {
  id: string;
  status: 'approved' | 'open' | 'duplicate' | 'rejected';
  company: CompanyItem | null;
  reason: string;
}

export interface UsageResponse {
  reviews_used_today: number;
  daily_quota: number;
  remaining_today: number;
  resets_at_ist: string;
  reset_label: string;
  shared_tokens_used_today: number;
  shared_token_limit: number;
  shared_budget_exhausted: boolean;
  has_byo_key: boolean;
  byo_key_last4: string | null;
  byo_key_validated_at: string | null;
}

export interface GroqKeyResponse {
  has_byo_key: boolean;
  byo_key_last4: string | null;
  byo_key_validated_at: string | null;
}

export interface MatchJobSummary {
  id?: string;
  title: string;
  company: string;
  location: string | null;
  remote_flag: boolean | null;
  job_type: string | null;
  canonical_url: string;
  apply_url: string | null;
  source_key: string;
  sources?: string[];
  posted_at: string | null;
  description?: string | null;
}

export interface MatchJobFacts {
  required_skills: string[];
  seniority: string | null;
  domain: string | null;
  summary: string | null;
}

export interface MatchItem {
  id: string;
  job_id: string;
  quick_score: number;
  ai_score: number | null;
  ai_reasoning: string | null;
  key_matches: string[];
  status: MatchStatus;
  seen_at: string | null;
  notified_at?: string | null;
  created_at: string;
  job: MatchJobSummary;
  job_facts?: MatchJobFacts | null;
}

export interface MatchDetail extends MatchItem {
  job: MatchJobSummary & {
    description: string | null;
    sources: string[];
  };
  job_facts: MatchJobFacts | null;
}

export interface MatchesQueryParams {
  status?: MatchStatus;
  source?: string;
  min_score?: number;
  q?: string;
  days?: number;
  score_type?: 'ai' | 'quick';
  sort?: 'score' | 'date';
  page?: number;
  page_size?: number;
}

export interface MatchesResponse {
  items: MatchItem[];
  total: number;
  page: number;
  page_size: number;
  unread_count: number;
  next_run_eta: string;
}

export interface MatchStatusUpdateRequest {
  status: MatchStatus;
}

export interface MatchStatusUpdateResponse {
  id: string;
  status: MatchStatus;
  seen_at: string | null;
}

export interface NotificationItem {
  id: string;
  user_id?: string;
  run_id: string | null;
  type: string;
  channel: 'email' | 'in_app' | string;
  payload: Record<string, unknown>;
  sent_at: string;
  read_at: string | null;
  clicked_at: string | null;
  status: string;
  error?: string | null;
}

export interface NotificationsQueryParams {
  limit?: number;
  offset?: number;
  unread_only?: boolean;
}

export interface NotificationsResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
}

export interface NotificationReadResponse {
  id: string;
  read_at: string;
}

export interface NotificationReadAllResponse {
  updated: number;
}

export interface AccountPauseRequest {
  paused?: boolean;
}

export interface AccountPauseResponse {
  status: 'paused' | 'active';
}

export interface AccountExportApiKeyMeta {
  provider: string;
  last4: string;
  validated_at: string | null;
}

export interface AccountExport {
  exported_at?: string;
  user: Record<string, unknown>;
  profile: Record<string, unknown> | null;
  preferences: Record<string, unknown> | null;
  matches: Record<string, unknown>[];
  notifications: Record<string, unknown>[];
  company_suggestions: Record<string, unknown>[];
  llm_usage: Record<string, unknown>[];
  api_keys: AccountExportApiKeyMeta[];
}

export interface AccountDeleteRequest {
  confirm?: string;
}

export interface AccountDeleteResponse {
  deleted: boolean;
}
