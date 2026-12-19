import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { Session } from '@supabase/supabase-js';
import type { ReactNode } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext, type AuthContextValue } from '../context/authContextValue';
import * as apiModule from '../lib/api';
import { AccountPage } from '../pages/AccountPage';
import { PreferencesPage } from '../pages/PreferencesPage';
import { ProfilePage } from '../pages/ProfilePage';
import type {
  MatchesResponse,
  MeResponse,
  Preferences,
  Profile,
  ResumeUploadResponse,
  SourcesResponse,
} from '../types/api';

const mockSession = {
  access_token: 'test-jwt-token',
  token_type: 'bearer',
  expires_in: 3600,
  refresh_token: 'refresh',
  user: {
    id: 'user-1',
    email: 'alex@example.com',
  },
} as unknown as Session;

function makeMe(overrides: Partial<MeResponse> = {}): MeResponse {
  return {
    id: 'user-1',
    email: 'alex@example.com',
    name: 'Alex Rivera',
    role: 'user',
    status: 'active',
    onboarding_step: 8,
    has_profile: true,
    has_preferences: true,
    ...overrides,
  };
}

function makeAuthValue(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  return {
    session: mockSession,
    me: makeMe(),
    loading: false,
    error: null,
    isConfigured: true,
    signInWithGoogle: vi.fn().mockResolvedValue(undefined),
    signOut: vi.fn().mockResolvedValue(undefined),
    refreshMe: vi.fn().mockResolvedValue(null),
    ...overrides,
  };
}

const appAuthState: AuthContextValue = makeAuthValue();

vi.mock('../context/AuthContext', () => ({
  AuthProvider: ({ children }: { children: ReactNode }) => (
    <AuthContext.Provider value={appAuthState}>{children}</AuthContext.Provider>
  ),
}));

// Import App after AuthContext module mock is registered
import { App } from '../App';

function makeProfile(overrides: Partial<Profile> = {}): Profile {
  return {
    user_id: 'user-1',
    headline: 'CS Junior seeking Backend Internships',
    skills: ['Python', 'TypeScript'],
    education: [{ summary: 'B.S. CS, State University' }],
    experience: [{ summary: 'SWE Club Lead' }],
    experience_level: 'intern',
    resume_hash: 'sha256-abc',
    has_resume: true,
    profile_digest: 'CS Junior Python TypeScript',
    updated_at: '2026-12-09T10:00:00Z',
    ...overrides,
  };
}

function makePreferences(overrides: Partial<Preferences> = {}): Preferences {
  return {
    job_types: ['Internship'],
    target_roles: ['Software Engineer Intern'],
    fields: ['Software & Engineering'],
    include_keywords: ['Python'],
    exclude_keywords: ['unpaid'],
    exclude_companies: [],
    locations: ['Remote'],
    remote_mode: 'any',
    min_stipend: 20000,
    max_age_days: 7,
    min_quick_score: 50,
    enabled_sources: ['ats_greenhouse'],
    watchlist_company_ids: ['11111111-1111-4111-8111-111111111111'],
    muted_company_ids: ['22222222-2222-4222-8222-222222222222'],
    digest_mode: 'both',
    updated_at: '2026-12-09T10:00:00Z',
    ...overrides,
  };
}

function makeSourcesResponse(): SourcesResponse {
  return {
    sources: [
      {
        key: 'ats_greenhouse',
        display_name: 'Greenhouse',
        kind: 'ats_api',
        globally_enabled: true,
        status: 'healthy',
        avg_yield: 16,
        last_success_at: '2026-12-10T03:30:00Z',
        company_count: 120,
      },
      {
        key: 'remotive',
        display_name: 'Remotive',
        kind: 'feed',
        globally_enabled: true,
        status: 'healthy',
        avg_yield: 9,
        last_success_at: '2026-12-10T03:30:00Z',
        company_count: 0,
      },
    ],
    enabled_sources: ['ats_greenhouse'],
  };
}

function makeEmptyMatches(): MatchesResponse {
  return {
    items: [],
    total: 0,
    page: 1,
    page_size: 20,
    unread_count: 0,
    next_run_eta: '2026-12-10T15:30:00Z',
  };
}

function renderWithAuth(
  ui: ReactNode,
  authOverrides: Partial<AuthContextValue> = {},
  initialEntries: string[] = ['/preferences'],
) {
  const authValue = makeAuthValue(authOverrides);
  const rendered = render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </AuthContext.Provider>,
  );
  return { ...rendered, authValue };
}

describe('PreferencesPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('loads preferences & sources, toggles FieldTooltip, and saves omitting watchlist/muted IDs', async () => {
    vi.spyOn(apiModule, 'getPreferences').mockResolvedValue(makePreferences());
    vi.spyOn(apiModule, 'getSources').mockResolvedValue(makeSourcesResponse());
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockImplementation(async (payload) => makePreferences(payload));

    renderWithAuth(<PreferencesPage />, {}, ['/preferences']);

    expect(await screen.findByRole('heading', { name: /^preferences$/i })).toBeInTheDocument();
    expect(
      screen.getByText(/1 followed, 1 muted\) are preserved automatically/i),
    ).toBeInTheDocument();

    // Toggle FieldTooltip ("What does opportunity types do?")
    const tooltipBtn = screen.getByRole('button', { name: /what does opportunity types do\?/i });
    expect(tooltipBtn).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
    fireEvent.click(tooltipBtn);
    expect(tooltipBtn).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('note')).toHaveTextContent(/controls which employment types/i);

    // Toggle Co-op, switch remote mode, enable Remotive source, save
    fireEvent.click(screen.getByRole('button', { name: /^co-op$/i }));
    fireEvent.click(screen.getByLabelText(/remote only/i));
    fireEvent.click(screen.getByLabelText(/remotive/i));
    fireEvent.click(screen.getByRole('button', { name: /save preferences/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledTimes(1);
    });

    const savedPayload = updatePrefsSpy.mock.calls[0]?.[0];
    if (!savedPayload) {
      throw new Error('Expected updatePreferences to be called with a payload');
    }
    expect(savedPayload).toMatchObject({
      job_types: ['Internship', 'Co-op'],
      remote_mode: 'remote',
      enabled_sources: ['ats_greenhouse', 'remotive'],
    });
    expect('watchlist_company_ids' in savedPayload).toBe(false);
    expect('muted_company_ids' in savedPayload).toBe(false);

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Preferences saved. Your next scheduled scan will use these settings.',
    );
  });

  it('shows Retry sources when getSources fails transiently and omits enabled_sources on save', async () => {
    vi.spyOn(apiModule, 'getPreferences').mockResolvedValue(makePreferences());
    const sourcesSpy = vi
      .spyOn(apiModule, 'getSources')
      .mockRejectedValueOnce(new Error('Sources API down'))
      .mockResolvedValueOnce(makeSourcesResponse());
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockImplementation(async (payload) => makePreferences(payload));

    renderWithAuth(<PreferencesPage />, {}, ['/preferences']);

    expect(await screen.findByRole('heading', { name: /^preferences$/i })).toBeInTheDocument();
    const retryBtn = await screen.findByRole('button', { name: /retry sources/i });
    expect(screen.getByRole('alert')).toHaveTextContent('Sources API down');

    // Saving while sources failed must NOT overwrite enabled_sources
    fireEvent.click(screen.getByRole('button', { name: /save preferences/i }));
    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledTimes(1);
    });
    const payload = updatePrefsSpy.mock.calls[0]?.[0];
    if (!payload) {
      throw new Error('Expected updatePreferences to be called with a payload');
    }
    expect('enabled_sources' in payload).toBe(false);

    // Retrying sources loads them cleanly
    fireEvent.click(retryBtn);
    await waitFor(() => {
      expect(sourcesSpy).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByLabelText(/greenhouse/i)).toBeInTheDocument();
  });

  it('shows load error with Try again when getPreferences fails', async () => {
    vi.spyOn(apiModule, 'getPreferences')
      .mockRejectedValueOnce(new Error('Prefs unreachable'))
      .mockResolvedValueOnce(makePreferences());
    vi.spyOn(apiModule, 'getSources').mockResolvedValue(makeSourcesResponse());

    renderWithAuth(<PreferencesPage />, {}, ['/preferences']);

    expect(await screen.findByRole('heading', { name: /unable to load preferences/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('heading', { name: /^preferences$/i })).toBeInTheDocument();
  });
});

describe('ProfilePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders overwrite & never-kept PDF disclosures, handles PDF re-upload, and saves manual edits', async () => {
    vi.spyOn(apiModule, 'getProfile').mockResolvedValue(makeProfile({ has_resume: true }));
    const uploadResponse: ResumeUploadResponse = {
      ...makeProfile({
        headline: 'Updated ML Student',
        skills: ['Python', 'PyTorch'],
        has_resume: true,
      }),
      llm_structured: true,
    };
    const uploadSpy = vi.spyOn(apiModule, 'uploadResume').mockResolvedValue(uploadResponse);
    const updateProfileSpy = vi
      .spyOn(apiModule, 'updateProfile')
      .mockImplementation(async (payload) => makeProfile(payload));

    renderWithAuth(<ProfilePage />, {}, ['/profile']);

    expect(await screen.findByRole('heading', { name: /^profile$/i })).toBeInTheDocument();
    expect(screen.getByText(/overwrites previous extracted details:/i)).toBeInTheDocument();
    expect(screen.getByText(/uploaded pdfs are never kept:/i)).toBeInTheDocument();
    expect(screen.getByText('Resume text on file (original PDF deleted)')).toBeInTheDocument();

    // Client-side non-PDF rejection
    const fileInput = screen.getByLabelText(/upload replacement pdf/i) as HTMLInputElement;
    fireEvent.change(fileInput, {
      target: {
        files: [new File(['bad'], 'cv.txt', { type: 'text/plain' })],
      },
    });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Please choose a PDF file (.pdf). Other document formats are not supported.',
    );
    expect(uploadSpy).not.toHaveBeenCalled();

    // Valid PDF upload
    const pdf = new File(['%PDF-1.4 content'], 'new_cv.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [pdf] } });

    await waitFor(() => {
      expect(uploadSpy).toHaveBeenCalledWith(pdf);
    });
    expect(
      await screen.findByText(
        /resume parsed and profile fields updated below\. original pdf was deleted immediately\./i,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('Extracted with AI')).toBeInTheDocument();

    // Edit headline and save manually
    fireEvent.change(screen.getByLabelText(/^headline$/i), {
      target: { value: 'Final Year CS & AI Intern' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save profile/i }));

    await waitFor(() => {
      expect(updateProfileSpy).toHaveBeenCalledWith({
        headline: 'Final Year CS & AI Intern',
        experience_level: 'intern',
        skills: ['Python', 'PyTorch'],
        education: [{ summary: 'B.S. CS, State University' }],
        experience: [{ summary: 'SWE Club Lead' }],
      });
    });
    expect(
      await screen.findByText('Profile saved. Future job matches will use these updated details.'),
    ).toBeInTheDocument();
  });
});

describe('AccountPage', () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiModule, 'getPreferences').mockResolvedValue(makePreferences());
  });

  afterEach(() => {
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
  });

  it('pauses and resumes agent while refreshing auth state', async () => {
    const pauseSpy = vi
      .spyOn(apiModule, 'pauseAccount')
      .mockResolvedValueOnce({ status: 'paused' })
      .mockResolvedValueOnce({ status: 'active' });
    const refreshMe = vi.fn().mockResolvedValue(makeMe({ status: 'paused' }));

    const first = renderWithAuth(<AccountPage />, { me: makeMe({ status: 'active' }), refreshMe }, [
      '/account',
    ]);

    expect(await screen.findByText('Active')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /pause agent/i }));

    await waitFor(() => {
      expect(pauseSpy).toHaveBeenCalledWith(true);
      expect(refreshMe).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByRole('status')).toHaveTextContent(/agent paused\./i);
    first.unmount();

    const refreshActive = vi.fn().mockResolvedValue(makeMe({ status: 'active' }));
    renderWithAuth(<AccountPage />, { me: makeMe({ status: 'paused' }), refreshMe: refreshActive }, [
      '/account',
    ]);

    expect(await screen.findByText('Paused')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /resume agent/i }));
    await waitFor(() => {
      expect(pauseSpy).toHaveBeenCalledWith(false);
      expect(refreshActive).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByRole('status')).toHaveTextContent(/agent resumed\./i);
  });

  it('updates digest schedule via updatePreferences({ digest_mode })', async () => {
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockResolvedValue(makePreferences({ digest_mode: 'evening' }));

    renderWithAuth(<AccountPage />, {}, ['/account']);

    const eveningRadio = await screen.findByLabelText(/evening only/i);
    fireEvent.click(eveningRadio);
    fireEvent.click(screen.getByRole('button', { name: /save digest setting/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledWith({ digest_mode: 'evening' });
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Email digest schedule updated.');
  });

  it('exports user data with URL.createObjectURL/revokeObjectURL stubbed and restored', async () => {
    const exportBlob = new Blob([JSON.stringify({ user: { id: 'user-1' } })], {
      type: 'application/json',
    });
    const exportSpy = vi.spyOn(apiModule, 'downloadAccountExport').mockResolvedValue(exportBlob);
    const createUrlMock = vi.fn().mockReturnValue('blob:http://localhost/export-1');
    const revokeUrlMock = vi.fn();
    URL.createObjectURL = createUrlMock;
    URL.revokeObjectURL = revokeUrlMock;
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    renderWithAuth(<AccountPage />, {}, ['/account']);
    await screen.findByLabelText(/evening only/i);

    fireEvent.click(screen.getByRole('button', { name: /export my data/i }));

    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledTimes(1);
      expect(createUrlMock).toHaveBeenCalledWith(exportBlob);
      expect(anchorClickSpy).toHaveBeenCalledTimes(1);
      expect(revokeUrlMock).toHaveBeenCalledWith('blob:http://localhost/export-1');
    });
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Downloaded internship-agent-export.json (private API keys are never included).',
    );
  });

  it('requires typing DELETE in confirmation modal before calling deleteAccount, signOut, and navigating to /login', async () => {
    const deleteSpy = vi.spyOn(apiModule, 'deleteAccount').mockResolvedValue({ deleted: true });
    const signOut = vi.fn().mockResolvedValue(undefined);

    renderWithAuth(
      <Routes>
        <Route path="/account" element={<AccountPage />} />
        <Route path="/login" element={<div>Login Page Destination</div>} />
      </Routes>,
      { signOut },
      ['/account'],
    );

    await screen.findByLabelText(/evening only/i);

    fireEvent.click(screen.getByRole('button', { name: /delete my account and data/i }));
    const dialog = screen.getByRole('dialog', { name: /delete your account permanently\?/i });

    const confirmBtn = within(dialog).getByRole('button', {
      name: /confirm permanent deletion/i,
    });
    expect(confirmBtn).toBeDisabled();

    const confirmInput = within(dialog).getByLabelText(/type delete to confirm/i);
    fireEvent.change(confirmInput, { target: { value: 'delete' } });
    expect(confirmBtn).toBeDisabled();

    fireEvent.change(confirmInput, { target: { value: 'DELETE' } });
    expect(confirmBtn).toBeEnabled();

    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith('DELETE');
      expect(signOut).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText('Login Page Destination')).toBeInTheDocument();
  });
});

describe('App.tsx routing and PlaceholderPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.assign(appAuthState, makeAuthValue());
    vi.spyOn(apiModule, 'getNotifications').mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
    });
    vi.spyOn(apiModule, 'getSources').mockResolvedValue(makeSourcesResponse());
    vi.spyOn(apiModule, 'getMatches').mockResolvedValue(makeEmptyMatches());
  });

  afterEach(() => {
    window.history.pushState({}, '', '/');
  });

  it('renders SourcesPage for /sources and PlaceholderPage for /usage', async () => {
    vi.spyOn(apiModule, 'getSources').mockResolvedValue({
      sources: [
        {
          key: 'ats_greenhouse',
          display_name: 'Greenhouse ATS',
          kind: 'ats_api',
          globally_enabled: true,
          status: 'healthy',
          avg_yield: 12,
          last_success_at: null,
          company_count: 18,
        },
      ],
      enabled_sources: ['ats_greenhouse'],
    });
    vi.spyOn(apiModule, 'getCompanies').mockResolvedValue({
      items: [
        {
          id: '11111111-1111-4111-8111-111111111111',
          name: 'Acme Corp',
          domain: 'acme.com',
          careers_url: 'https://acme.com/careers',
          ats_type: 'greenhouse',
          status: 'verified',
          tags: ['India'],
          last_job_count: 4,
        },
      ],
      total: 1,
      watchlist_company_ids: [],
      muted_company_ids: [],
    });
    const suggestSpy = vi.spyOn(apiModule, 'suggestCompany').mockResolvedValue({
      id: 'sug-1',
      status: 'approved',
      company: {
        id: '22222222-2222-4222-8222-222222222222',
        name: 'Linear',
        domain: 'linear.app',
        careers_url: 'https://linear.app/careers',
        ats_type: 'ashby',
        status: 'verified',
        tags: [],
        last_job_count: 3,
      },
      reason: 'Verified via ashby (3 openings found).',
    });

    window.history.pushState({}, '', '/sources');
    const first = render(<App />);

    expect(
      await screen.findByRole('heading', { name: 'Sources & Companies' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Greenhouse ATS')).toBeInTheDocument();
    expect(screen.getByText('18 companies tracked')).toBeInTheDocument();
    expect(screen.getByText('Acme Corp')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/company name or careers url/i), {
      target: { value: 'https://linear.app/careers' },
    });
    fireEvent.click(screen.getByRole('button', { name: /suggest company/i }));
    await waitFor(() => {
      expect(suggestSpy).toHaveBeenCalledWith('https://linear.app/careers');
    });
    expect(await screen.findByText('Linear')).toBeInTheDocument();
    first.unmount();

    vi.spyOn(apiModule, 'getUsage').mockResolvedValue({
      reviews_used_today: 2,
      daily_quota: 4,
      remaining_today: 2,
      resets_at_ist: '2026-12-18T18:30:00+05:30',
      reset_label: '12:00 AM IST',
      shared_tokens_used_today: 12000,
      shared_token_limit: 200000,
      shared_budget_exhausted: false,
      has_byo_key: false,
      byo_key_last4: null,
      byo_key_validated_at: null,
    });
    const saveKeySpy = vi.spyOn(apiModule, 'saveGroqKey').mockResolvedValue({
      has_byo_key: true,
      byo_key_last4: '9999',
      byo_key_validated_at: '2026-12-18T12:00:00Z',
    });

    window.history.pushState({}, '', '/usage');
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Usage & Quota' })).toBeInTheDocument();
    expect(await screen.findByText(/AI reviews today: 2 of 4, resets at 12:00 AM IST/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/groq api key/i), {
      target: { value: 'gsk_test_key_123456789999' },
    });
    fireEvent.click(screen.getByRole('button', { name: /verify & save key/i }));
    await waitFor(() => {
      expect(saveKeySpy).toHaveBeenCalledWith('gsk_test_key_123456789999');
    });
  });

  it('allows admin users on /admin and redirects non-admin users to /matches', async () => {
    vi.spyOn(apiModule, 'getAdminOverview').mockResolvedValue({
      signups_total: 12,
      active_users: 10,
      dau: 5,
      wau: 9,
      onboarding_completion_pct: 83.3,
      matches_viewed: 40,
      matches_saved: 8,
      matches_applied: 3,
      digest_clicks: 6,
      error_rate_pct: 0,
      active_alerts: [],
    });
    Object.assign(appAuthState, makeAuthValue({ me: makeMe({ role: 'admin' }) }));
    window.history.pushState({}, '', '/admin');
    const adminRender = render(<App />);

    expect(await screen.findByRole('heading', { name: 'Admin Console' })).toBeInTheDocument();
    expect(await screen.findByText('Total Signups')).toBeInTheDocument();
    adminRender.unmount();

    Object.assign(appAuthState, makeAuthValue({ me: makeMe({ role: 'user' }) }));
    window.history.pushState({}, '', '/admin');
    render(<App />);

    expect(await screen.findByRole('heading', { name: 'Matches Inbox' })).toBeInTheDocument();
  });

  it('redirects unknown * route to /matches when authenticated and /login when unauthenticated', async () => {
    Object.assign(appAuthState, makeAuthValue({ me: makeMe({ onboarding_step: 8 }) }));
    window.history.pushState({}, '', '/unknown-route-xyz');
    const authedRender = render(<App />);

    expect(await screen.findByRole('heading', { name: 'Matches Inbox' })).toBeInTheDocument();
    authedRender.unmount();

    Object.assign(appAuthState, makeAuthValue({ session: null, me: null }));
    window.history.pushState({}, '', '/unknown-route-xyz');
    render(<App />);

    expect(
      await screen.findByRole('heading', { name: /sign in to autonomous internship agent/i }),
    ).toBeInTheDocument();
  });
});
