import { getAccessToken } from './supabase';
import type {
  AccountDeleteResponse,
  AccountPauseResponse,
  CompaniesQueryParams,
  CompaniesResponse,
  CompanySuggestResponse,
  GroqKeyResponse,
  InviteRedeemResponse,
  MatchDetail,
  MatchesQueryParams,
  MatchesResponse,
  MatchStatus,
  MatchStatusUpdateResponse,
  MeResponse,
  NotificationReadAllResponse,
  NotificationReadResponse,
  NotificationsQueryParams,
  NotificationsResponse,
  OnboardingCompleteResponse,
  OnboardingStepResponse,
  Preferences,
  PreferencesUpdateRequest,
  Profile,
  ProfileUpdateRequest,
  ResumeUploadResponse,
  SourcesResponse,
  SourcesUpdateResponse,
  UsageResponse,
  WatchlistUpdateRequest,
  WatchlistUpdateResponse,
} from '../types/api';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly detail: unknown;

  constructor(
    status: number,
    message: string,
    code: string | null = null,
    detail: unknown = null,
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  headers?: Record<string, string>;
  token?: string | null;
  signal?: AbortSignal;
}

function buildUrl(
  path: string,
  query?: Record<string, string | number | boolean | undefined | null>,
): string {
  if (!query) {
    return path;
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') {
      params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let payload: unknown = null;
  const contentType = res.headers.get('content-type') ?? '';
  try {
    if (contentType.includes('application/json')) {
      payload = await res.json();
    } else {
      const text = await res.text();
      if (text) {
        try {
          payload = JSON.parse(text);
        } catch {
          payload = text;
        }
      }
    }
  } catch {
    payload = null;
  }

  let code: string | null = null;
  let message = res.statusText || `Request failed (${res.status})`;
  let detail: unknown = payload;

  if (payload && typeof payload === 'object') {
    const body = payload as Record<string, unknown>;
    detail = body.detail ?? payload;
    if (typeof body.code === 'string') {
      code = body.code;
    }
    if (typeof body.detail === 'string') {
      message = body.detail;
    } else if (body.detail && typeof body.detail === 'object') {
      const detailObj = body.detail as Record<string, unknown>;
      if (typeof detailObj.code === 'string') {
        code = detailObj.code;
      }
      if (typeof detailObj.message === 'string') {
        message = detailObj.message;
      }
    } else if (typeof body.message === 'string') {
      message = body.message;
    }
  } else if (typeof payload === 'string' && payload.trim()) {
    message = payload.trim();
  }

  return new ApiError(res.status, message, code, detail);
}

async function sendRequest(path: string, options: RequestOptions = {}): Promise<Response> {
  const { method = 'GET', body, query, headers = {}, token, signal } = options;
  const url = buildUrl(path, query);
  const resolvedToken = token !== undefined ? token : await getAccessToken();

  const requestHeaders = new Headers(headers);
  if (resolvedToken) {
    requestHeaders.set('Authorization', `Bearer ${resolvedToken}`);
  }

  let requestBody: BodyInit | undefined;
  if (body instanceof FormData) {
    requestBody = body;
  } else if (body !== undefined) {
    if (!requestHeaders.has('Content-Type')) {
      requestHeaders.set('Content-Type', 'application/json');
    }
    requestBody = JSON.stringify(body);
  }

  const res = await fetch(url, {
    method,
    headers: requestHeaders,
    body: requestBody,
    signal,
  });

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  return res;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const res = await sendRequest(path, options);
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function requestBlob(path: string, options: RequestOptions = {}): Promise<Blob> {
  const res = await sendRequest(path, options);
  return await res.blob();
}

export async function getMe(): Promise<MeResponse> {
  return await request<MeResponse>('/api/me');
}

export async function redeemInvite(code: string): Promise<InviteRedeemResponse> {
  return await request<InviteRedeemResponse>('/api/invites/redeem', {
    method: 'POST',
    body: { code },
  });
}

export async function updateOnboardingStep(
  onboardingStep: number,
): Promise<OnboardingStepResponse> {
  return await request<OnboardingStepResponse>('/api/me/onboarding-step', {
    method: 'PATCH',
    body: { onboarding_step: onboardingStep },
  });
}

export async function getProfile(): Promise<Profile> {
  return await request<Profile>('/api/profile');
}

export async function updateProfile(payload: ProfileUpdateRequest): Promise<Profile> {
  return await request<Profile>('/api/profile', {
    method: 'PUT',
    body: payload,
  });
}

export async function uploadResume(file: File): Promise<ResumeUploadResponse> {
  const formData = new FormData();
  formData.append('file', file);
  return await request<ResumeUploadResponse>('/api/profile/resume', {
    method: 'POST',
    body: formData,
  });
}

export async function completeOnboarding(
  acceptPrivacy = true,
): Promise<OnboardingCompleteResponse> {
  return await request<OnboardingCompleteResponse>('/api/onboarding/complete', {
    method: 'POST',
    body: { accept_privacy: acceptPrivacy },
  });
}

export async function getPreferences(): Promise<Preferences> {
  return await request<Preferences>('/api/preferences');
}

export async function updatePreferences(
  payload: PreferencesUpdateRequest,
): Promise<Preferences> {
  return await request<Preferences>('/api/preferences', {
    method: 'PUT',
    body: payload,
  });
}

export async function getSources(): Promise<SourcesResponse> {
  return await request<SourcesResponse>('/api/sources');
}

export async function updateEnabledSources(
  enabledSources: string[],
): Promise<SourcesUpdateResponse> {
  return await request<SourcesUpdateResponse>('/api/preferences/sources', {
    method: 'PUT',
    body: { enabled_sources: enabledSources },
  });
}

export async function getCompanies(
  params?: CompaniesQueryParams,
): Promise<CompaniesResponse> {
  return await request<CompaniesResponse>('/api/companies', {
    query: params ? { ...params } : undefined,
  });
}

export async function updateWatchlist(
  payload: WatchlistUpdateRequest,
): Promise<WatchlistUpdateResponse> {
  return await request<WatchlistUpdateResponse>('/api/watchlist', {
    method: 'PUT',
    body: payload,
  });
}

export async function suggestCompany(nameOrUrl: string): Promise<CompanySuggestResponse> {
  return await request<CompanySuggestResponse>('/api/companies/suggest', {
    method: 'POST',
    body: { name_or_url: nameOrUrl },
  });
}

export async function getUsage(): Promise<UsageResponse> {
  return await request<UsageResponse>('/api/usage');
}

export async function saveGroqKey(apiKey: string): Promise<GroqKeyResponse> {
  return await request<GroqKeyResponse>('/api/keys/groq', {
    method: 'PUT',
    body: { api_key: apiKey },
  });
}

export async function deleteGroqKey(): Promise<GroqKeyResponse> {
  return await request<GroqKeyResponse>('/api/keys/groq', {
    method: 'DELETE',
  });
}

export async function getAdminOverview(): Promise<Record<string, unknown>> {
  return await request<Record<string, unknown>>('/api/admin/overview');
}

export async function getAdminUsers(): Promise<{ items: Array<Record<string, unknown>>; total: number }> {
  return await request('/api/admin/users');
}

export async function updateAdminUserStatus(
  userId: string,
  status: 'active' | 'paused' | 'banned',
): Promise<{ id: string; status: string }> {
  return await request(`/api/admin/users/${userId}/status`, {
    method: 'PATCH',
    body: { status },
  });
}

export async function getAdminInvites(): Promise<{ items: Array<Record<string, unknown>>; total: number }> {
  return await request('/api/admin/invites');
}

export async function createAdminInvite(payload: {
  max_uses: number;
  expires_in_days?: number;
  note?: string;
}): Promise<Record<string, unknown>> {
  return await request('/api/admin/invites', {
    method: 'POST',
    body: payload,
  });
}

export async function revokeAdminInvite(inviteId: string): Promise<{ id: string; revoked: boolean }> {
  return await request(`/api/admin/invites/${inviteId}/revoke`, { method: 'POST' });
}

export async function getAdminSources(): Promise<{ items: Array<Record<string, unknown>> }> {
  return await request('/api/admin/sources');
}

export async function toggleAdminSource(
  sourceKey: string,
  globallyEnabled: boolean,
): Promise<{ key: string; globally_enabled: boolean }> {
  return await request(`/api/admin/sources/${sourceKey}`, {
    method: 'PATCH',
    body: { globally_enabled: globallyEnabled },
  });
}

export async function probeAdminSource(sourceKey: string): Promise<{ key: string; healthy: boolean; status: string }> {
  return await request(`/api/admin/sources/${sourceKey}/probe`, { method: 'POST' });
}

export async function getAdminCompanies(statusFilter?: string): Promise<{ items: Array<Record<string, unknown>>; total: number }> {
  return await request('/api/admin/companies', {
    query: statusFilter ? { status: statusFilter } : undefined,
  });
}

export async function importAdminCompaniesCsv(csvText: string, runDetection = false): Promise<Record<string, number>> {
  return await request('/api/admin/companies/import', {
    method: 'POST',
    body: { csv_text: csvText, run_detection: runDetection },
  });
}

export async function redetectAdminCompany(companyId: string): Promise<Record<string, unknown>> {
  return await request(`/api/admin/companies/${companyId}/redetect`, { method: 'POST' });
}

export async function getAdminSuggestions(): Promise<{ items: Array<Record<string, unknown>> }> {
  return await request('/api/admin/suggestions');
}

export async function reviewAdminSuggestion(
  suggestionId: string,
  action: 'approve' | 'reject',
): Promise<{ id: string; status: string }> {
  return await request(`/api/admin/suggestions/${suggestionId}/review`, {
    method: 'POST',
    body: { action },
  });
}

export async function getAdminRuns(): Promise<{ gh_minutes_this_month: number; items: Array<Record<string, unknown>> }> {
  return await request('/api/admin/runs');
}

export async function getAdminRunEvents(runId: string): Promise<{ run_id: string; items: Array<Record<string, unknown>> }> {
  return await request(`/api/admin/runs/${runId}/events`);
}

export async function triggerAdminPipelineRun(): Promise<{ triggered: boolean; repo: string }> {
  return await request('/api/admin/runs/trigger', { method: 'POST' });
}

export async function getAdminLlmUsage(): Promise<Record<string, unknown>> {
  return await request('/api/admin/llm-usage');
}

export async function getAdminInfra(): Promise<Record<string, unknown>> {
  return await request('/api/admin/infra');
}

export async function getAdminAudit(): Promise<{ items: Array<Record<string, unknown>> }> {
  return await request('/api/admin/audit');
}

export async function getMatches(params?: MatchesQueryParams): Promise<MatchesResponse> {
  return await request<MatchesResponse>('/api/matches', {
    query: params ? { ...params } : undefined,
  });
}

export async function getMatchDetail(
  id: string,
  tracking?: { ref?: string; nid?: string },
): Promise<MatchDetail> {
  return await request<MatchDetail>(`/api/matches/${encodeURIComponent(id)}`, {
    query: tracking ? { ref: tracking.ref, nid: tracking.nid } : undefined,
  });
}

export async function updateMatchStatus(
  id: string,
  status: MatchStatus,
): Promise<MatchStatusUpdateResponse> {
  return await request<MatchStatusUpdateResponse>(
    `/api/matches/${encodeURIComponent(id)}/status`,
    {
      method: 'PATCH',
      body: { status },
    },
  );
}

export async function getNotifications(
  params?: NotificationsQueryParams,
): Promise<NotificationsResponse> {
  return await request<NotificationsResponse>('/api/notifications', {
    query: params ? { ...params } : undefined,
  });
}

export async function markNotificationRead(
  id: string,
): Promise<NotificationReadResponse> {
  return await request<NotificationReadResponse>(
    `/api/notifications/${encodeURIComponent(id)}/read`,
    {
      method: 'PATCH',
    },
  );
}

export async function markAllNotificationsRead(): Promise<NotificationReadAllResponse> {
  return await request<NotificationReadAllResponse>('/api/notifications/read-all', {
    method: 'POST',
  });
}

export async function pauseAccount(paused?: boolean): Promise<AccountPauseResponse> {
  return await request<AccountPauseResponse>('/api/account/pause', {
    method: 'POST',
    body: paused === undefined ? {} : { paused },
  });
}

export async function downloadAccountExport(): Promise<Blob> {
  return await requestBlob('/api/account/export');
}

export async function deleteAccount(confirm = 'DELETE'): Promise<AccountDeleteResponse> {
  return await request<AccountDeleteResponse>('/api/account', {
    method: 'DELETE',
    body: { confirm },
  });
}

export const api = {
  request,
  requestBlob,
  getMe,
  redeemInvite,
  updateOnboardingStep,
  getProfile,
  updateProfile,
  uploadResume,
  completeOnboarding,
  getPreferences,
  updatePreferences,
  getSources,
  updateEnabledSources,
  getCompanies,
  updateWatchlist,
  suggestCompany,
  getUsage,
  saveGroqKey,
  deleteGroqKey,
  getAdminOverview,
  getAdminUsers,
  updateAdminUserStatus,
  getAdminInvites,
  createAdminInvite,
  revokeAdminInvite,
  getAdminSources,
  toggleAdminSource,
  probeAdminSource,
  getAdminCompanies,
  importAdminCompaniesCsv,
  redetectAdminCompany,
  getAdminSuggestions,
  reviewAdminSuggestion,
  getAdminRuns,
  getAdminRunEvents,
  triggerAdminPipelineRun,
  getAdminLlmUsage,
  getAdminInfra,
  getAdminAudit,
  getMatches,
  getMatchDetail,
  updateMatchStatus,
  getNotifications,
  markNotificationRead,
  markAllNotificationsRead,
  pauseAccount,
  downloadAccountExport,
  deleteAccount,
};
