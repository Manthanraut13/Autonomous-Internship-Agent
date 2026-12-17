import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { Session } from '@supabase/supabase-js';
import type { ReactNode } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext, type AuthContextValue } from '../context/authContextValue';
import * as apiModule from '../lib/api';
import { LoginPage } from '../pages/LoginPage';
import { OnboardingWizard } from '../pages/onboarding/OnboardingWizard';
import { Step7Filters } from '../pages/onboarding/Step7Filters';
import type {
  CompaniesResponse,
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
    email: 'student@example.com',
  },
} as unknown as Session;

function makeMe(overrides: Partial<MeResponse> = {}): MeResponse {
  return {
    id: 'user-1',
    email: 'student@example.com',
    name: 'Priya Nair',
    role: 'user',
    status: 'active',
    onboarding_step: 1,
    has_profile: false,
    has_preferences: false,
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

function makeProfile(overrides: Partial<Profile> = {}): Profile {
  return {
    user_id: 'user-1',
    headline: null,
    skills: [],
    education: [],
    experience: [],
    experience_level: 'intern',
    resume_hash: null,
    has_resume: false,
    profile_digest: null,
    updated_at: null,
    ...overrides,
  };
}

function makePreferences(overrides: Partial<Preferences> = {}): Preferences {
  return {
    job_types: ['internship'],
    target_roles: [],
    fields: [],
    include_keywords: [],
    exclude_keywords: [],
    exclude_companies: [],
    locations: [],
    remote_mode: 'any',
    min_stipend: null,
    max_age_days: 7,
    min_quick_score: 40,
    enabled_sources: [],
    watchlist_company_ids: [],
    muted_company_ids: [],
    digest_mode: 'both',
    updated_at: null,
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
        avg_yield: 18,
        last_success_at: '2026-12-10T03:30:00Z',
        company_count: 140,
      },
      {
        key: 'ats_lever',
        display_name: 'Lever',
        kind: 'ats_api',
        globally_enabled: true,
        status: 'degraded',
        avg_yield: 9,
        last_success_at: '2026-12-09T15:30:00Z',
        company_count: 85,
      },
      {
        key: 'jsonld_careers',
        display_name: 'Direct Career Pages',
        kind: 'jsonld',
        globally_enabled: false,
        status: 'down',
        avg_yield: 0,
        last_success_at: null,
        company_count: 12,
      },
    ],
    enabled_sources: ['ats_greenhouse', 'ats_lever'],
  };
}

function makeCompaniesResponse(): CompaniesResponse {
  return {
    items: [
      {
        id: '11111111-1111-4111-8111-111111111111',
        name: 'Stripe',
        domain: 'stripe.com',
        careers_url: 'https://stripe.com/jobs',
        ats_type: 'greenhouse',
        status: 'verified',
        tags: ['fintech'],
        last_job_count: 14,
      },
      {
        id: '22222222-2222-4222-8222-222222222222',
        name: 'Linear',
        domain: 'linear.app',
        careers_url: 'https://linear.app/careers',
        ats_type: 'ashby',
        status: 'verified',
        tags: ['devtools'],
        last_job_count: 4,
      },
    ],
    total: 2,
    watchlist_company_ids: [],
    muted_company_ids: [],
  };
}

function renderWithAuth(
  ui: ReactNode,
  authOverrides: Partial<AuthContextValue> = {},
  initialEntries: Array<string | { pathname: string; state?: unknown }> = ['/login'],
) {
  const authValue = makeAuthValue(authOverrides);
  const rendered = render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </AuthContext.Provider>,
  );
  return { ...rendered, authValue };
}

describe('LoginPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders unauthenticated OAuth gate, /privacy link, and triggers signInWithGoogle', async () => {
    const signInWithGoogle = vi.fn().mockResolvedValue(undefined);
    renderWithAuth(<LoginPage />, {
      session: null,
      me: null,
      isConfigured: true,
      signInWithGoogle,
    });

    expect(
      screen.getByRole('heading', { name: /sign in to autonomous internship agent/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /privacy & data notice/i })).toHaveAttribute(
      'href',
      '/privacy',
    );

    const googleBtn = screen.getByRole('button', { name: /continue with google/i });
    expect(googleBtn).toBeEnabled();
    fireEvent.click(googleBtn);

    await waitFor(() => {
      expect(signInWithGoogle).toHaveBeenCalledTimes(1);
    });
  });

  it('disables Google OAuth button and shows alert when Supabase is not configured', () => {
    renderWithAuth(<LoginPage />, {
      session: null,
      me: null,
      isConfigured: false,
    });

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent(/google sign-in is not configured/i);
    expect(screen.getByRole('button', { name: /continue with google/i })).toBeDisabled();
  });

  it('displays error banner when signInWithGoogle rejects', async () => {
    const signInWithGoogle = vi.fn().mockRejectedValue(new Error('Popup closed by user'));
    renderWithAuth(<LoginPage />, {
      session: null,
      me: null,
      signInWithGoogle,
    });

    fireEvent.click(screen.getByRole('button', { name: /continue with google/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Popup closed by user');
    expect(screen.getByRole('button', { name: /continue with google/i })).toBeEnabled();
  });

  it('validates blank invite input without calling redeemInvite', async () => {
    const redeemSpy = vi.spyOn(apiModule, 'redeemInvite');
    renderWithAuth(<LoginPage />, {
      me: makeMe({ status: 'pending', email: 'newbie@example.com' }),
    });

    expect(screen.getByRole('heading', { name: /enter your invite code/i })).toBeInTheDocument();
    expect(screen.getByText('newbie@example.com')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: '   ' } });
    fireEvent.click(screen.getByRole('button', { name: /activate account/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Please enter your invite code.');
    expect(redeemSpy).not.toHaveBeenCalled();
  });

  it('redeems valid invite, calls refreshMe, and redirects to /onboarding or /matches', async () => {
    const redeemSpy = vi.spyOn(apiModule, 'redeemInvite').mockResolvedValue({
      status: 'active',
      invite_id: 'inv-1',
    });
    const refreshMe = vi.fn().mockResolvedValue(makeMe({ status: 'active', onboarding_step: 2 }));

    renderWithAuth(
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/onboarding" element={<div>Onboarding Route</div>} />
        <Route path="/matches" element={<div>Matches Route</div>} />
      </Routes>,
      {
        me: makeMe({ status: 'pending', onboarding_step: 0 }),
        refreshMe,
      },
      ['/login'],
    );

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: ' BETA-2026 ' } });
    fireEvent.click(screen.getByRole('button', { name: /activate account/i }));

    await waitFor(() => {
      expect(redeemSpy).toHaveBeenCalledWith('BETA-2026');
      expect(refreshMe).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText('Onboarding Route')).toBeInTheDocument();
  });

  it.each([
    {
      label: 'invalid',
      err: new apiModule.ApiError(400, 'Invalid invite code'),
      expected: 'That invite code is invalid. Double-check for typos and try again.',
    },
    {
      label: 'expired',
      err: new apiModule.ApiError(400, 'Invite code has expired'),
      expected: 'This invite code has expired. Ask your workspace organizer for a fresh code.',
    },
    {
      label: 'exhausted',
      err: new apiModule.ApiError(400, 'Invite code has reached its maximum usage'),
      expected:
        'This invite code has already reached its usage limit. Request a new code from your organizer.',
    },
    {
      label: 'revoked',
      err: new apiModule.ApiError(400, 'Invite code was revoked'),
      expected: 'This invite code has been revoked. Ask your workspace organizer for a new code.',
    },
    {
      label: '429 rate limit',
      err: new apiModule.ApiError(429, 'Rate limit exceeded'),
      expected: 'Too many failed invite attempts. Please wait 15 minutes and try again.',
    },
  ])('maps $label invite errors into plain-language alerts', async ({ err, expected }) => {
    vi.spyOn(apiModule, 'redeemInvite').mockRejectedValue(err);
    renderWithAuth(<LoginPage />, {
      me: makeMe({ status: 'pending' }),
    });

    fireEvent.change(screen.getByLabelText(/invite code/i), { target: { value: 'BAD-CODE' } });
    fireEvent.click(screen.getByRole('button', { name: /activate account/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(expected);
  });

  it('allows pending users to switch Google accounts via signOut', () => {
    const signOut = vi.fn().mockResolvedValue(undefined);
    renderWithAuth(<LoginPage />, {
      me: makeMe({ status: 'pending' }),
      signOut,
    });

    fireEvent.click(screen.getByRole('button', { name: /use a different google account/i }));
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it('handles connection issue retry and banned account sign out', () => {
    const refreshMe = vi.fn().mockResolvedValue(null);
    const signOut = vi.fn().mockResolvedValue(undefined);
    const { unmount } = renderWithAuth(<LoginPage />, {
      me: null,
      error: 'Backend unreachable',
      refreshMe,
      signOut,
    });

    expect(screen.getByRole('heading', { name: /connection issue/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(refreshMe).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: /sign out/i }));
    expect(signOut).toHaveBeenCalledTimes(1);
    unmount();

    const bannedSignOut = vi.fn().mockResolvedValue(undefined);
    renderWithAuth(<LoginPage />, {
      me: makeMe({ status: 'banned' }),
      signOut: bannedSignOut,
    });

    expect(screen.getByRole('heading', { name: /account suspended/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /sign out/i }));
    expect(bannedSignOut).toHaveBeenCalledTimes(1);
  });
});

describe('OnboardingWizard (Steps 1-8)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiModule, 'getProfile').mockResolvedValue(makeProfile());
    vi.spyOn(apiModule, 'getPreferences').mockResolvedValue(makePreferences());
    vi.spyOn(apiModule, 'updateOnboardingStep').mockImplementation(async (step) => ({
      onboarding_step: step,
    }));
  });

  it('resumes at clamped onboarding_step (step 0 -> Step 1, step 5 -> Step 5)', async () => {
    const first = renderWithAuth(
      <OnboardingWizard />,
      { me: makeMe({ onboarding_step: 0 }) },
      ['/onboarding'],
    );
    expect(await screen.findByRole('heading', { name: /welcome, priya nair/i })).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '1');
    first.unmount();

    renderWithAuth(
      <OnboardingWizard />,
      { me: makeMe({ onboarding_step: 5 }) },
      ['/onboarding'],
    );
    expect(
      await screen.findByRole('heading', { name: /where would you like to work\?/i }),
    ).toBeInTheDocument();
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '5');
  });

  it('renders load error screen with Try again and Sign out when hydration fails', async () => {
    vi.spyOn(apiModule, 'getProfile')
      .mockRejectedValueOnce(new Error('Network down'))
      .mockResolvedValueOnce(makeProfile());
    const signOut = vi.fn().mockResolvedValue(undefined);

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 1 }), signOut }, ['/onboarding']);

    const errorAlert = await screen.findByRole('alert');
    expect(within(errorAlert).getByRole('heading', { name: /could not load setup/i })).toBeInTheDocument();
    fireEvent.click(within(errorAlert).getByRole('button', { name: /sign out/i }));
    expect(signOut).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(await screen.findByRole('heading', { name: /welcome, priya nair/i })).toBeInTheDocument();
  });

  it('Step 1 displays §7.8 honesty copy, /privacy link, and advances via updateOnboardingStep(2)', async () => {
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');
    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 1 }) }, ['/onboarding']);

    expect(
      await screen.findByText(/we search company career pages and job apis, not every site/i),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /read the full privacy & data notice/i })).toHaveAttribute(
      'href',
      '/privacy',
    );

    fireEvent.click(screen.getByRole('button', { name: /get started/i }));

    await waitFor(() => {
      expect(stepSpy).toHaveBeenCalledWith(2);
    });
    expect(
      await screen.findByRole('heading', { name: /upload your resume \(optional\)/i }),
    ).toBeInTheDocument();
  });

  it('Step 2 rejects non-PDF, empty PDF, and >5 MB PDF client-side, then supports valid upload and skip', async () => {
    const uploadSpy = vi.spyOn(apiModule, 'uploadResume');
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 2 }) }, ['/onboarding']);

    const fileInput = (await screen.findByLabelText(/choose pdf file/i)) as HTMLInputElement;

    const badDoc = new File(['hello'], 'foo.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    fireEvent.change(fileInput, { target: { files: [badDoc] } });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Please choose a PDF file (.pdf). Other document formats are not supported.',
    );

    const emptyPdf = new File([], 'empty.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [emptyPdf] } });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'That PDF file is empty. Please choose another file or build your profile manually.',
    );

    const oversizedPdf = new File(['%PDF-1.4'], 'huge.pdf', { type: 'application/pdf' });
    Object.defineProperty(oversizedPdf, 'size', { value: 5 * 1024 * 1024 + 1 });
    fireEvent.change(fileInput, { target: { files: [oversizedPdf] } });
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'That file is larger than 5 MB. Please upload a smaller PDF or build your profile manually.',
    );
    expect(uploadSpy).not.toHaveBeenCalled();

    // Test manual skip before uploading
    fireEvent.click(screen.getByRole('button', { name: /build my profile manually \(skip\)/i }));
    await waitFor(() => {
      expect(stepSpy).toHaveBeenCalledWith(3);
    });
    expect(await screen.findByRole('heading', { name: /review your profile/i })).toBeInTheDocument();

    // Go back to Step 2 and test AI-structured upload + rule-extracted upload badge
    fireEvent.click(screen.getByRole('button', { name: /back/i }));
    const aiResponse: ResumeUploadResponse = {
      ...makeProfile({
        headline: 'CS Junior',
        skills: ['Python', 'TypeScript', 'SQL'],
        has_resume: true,
      }),
      llm_structured: true,
    };
    const ruleResponse: ResumeUploadResponse = {
      ...makeProfile({
        headline: 'CS Junior',
        skills: ['Python'],
        has_resume: true,
      }),
      llm_structured: false,
    };
    uploadSpy.mockResolvedValueOnce(aiResponse).mockResolvedValueOnce(ruleResponse);

    const validPdf = new File(['%PDF-1.4 resume text'], 'resume.pdf', {
      type: 'application/pdf',
    });
    const input2 = screen.getByLabelText(/choose pdf file/i) as HTMLInputElement;
    fireEvent.change(input2, { target: { files: [validPdf] } });

    expect(await screen.findByText('Resume details ready for review')).toBeInTheDocument();
    expect(screen.getByText('Extracted with AI')).toBeInTheDocument();
    expect(screen.getByText(/3 skills \(Python, TypeScript, SQL\)/i)).toBeInTheDocument();

    const replaceInput = screen.getByLabelText(/upload a different pdf/i) as HTMLInputElement;
    fireEvent.change(replaceInput, { target: { files: [validPdf] } });
    expect(await screen.findByText('Extracted automatically')).toBeInTheDocument();
  });

  it('Step 3 edits profile fields and calls updateProfile + updateOnboardingStep(4)', async () => {
    const updateProfileSpy = vi
      .spyOn(apiModule, 'updateProfile')
      .mockImplementation(async (payload) => makeProfile(payload));
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 3 }) }, ['/onboarding']);

    const headlineInput = await screen.findByLabelText(/profile headline/i);
    fireEvent.change(headlineInput, { target: { value: 'Backend & ML Intern' } });
    fireEvent.click(screen.getByLabelText(/entry-level \/ new grad/i));

    const skillsInput = screen.getByLabelText(/skills/i);
    fireEvent.change(skillsInput, { target: { value: 'FastAPI' } });
    fireEvent.click(screen.getByRole('button', { name: /add skill/i }));

    const eduInput = screen.getByLabelText(/^education$/i);
    fireEvent.change(eduInput, { target: { value: 'B.Tech CSE, IIT Delhi (2027)' } });
    fireEvent.keyDown(eduInput, { key: 'Enter' });

    const expInput = screen.getByLabelText(/experience & projects/i);
    fireEvent.change(expInput, { target: { value: 'Built search indexer' } });
    fireEvent.keyDown(expInput, { key: 'Enter' });

    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    await waitFor(() => {
      expect(updateProfileSpy).toHaveBeenCalledWith({
        headline: 'Backend & ML Intern',
        experience_level: 'entry',
        skills: ['FastAPI'],
        education: [{ summary: 'B.Tech CSE, IIT Delhi (2027)' }],
        experience: [{ summary: 'Built search indexer' }],
      });
      expect(stepSpy).toHaveBeenCalledWith(4);
    });
    expect(
      await screen.findByRole('heading', { name: /what roles are you looking for\?/i }),
    ).toBeInTheDocument();
  });

  it('Steps 4 & 5 save job interests and work mode/locations via updatePreferences', async () => {
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockImplementation(async (patch) => makePreferences(patch));
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 4 }) }, ['/onboarding']);

    await screen.findByRole('heading', { name: /what roles are you looking for\?/i });
    fireEvent.click(screen.getByRole('button', { name: /co-op/i }));
    fireEvent.change(screen.getByLabelText(/target roles/i), {
      target: { value: 'ML Intern' },
    });
    fireEvent.click(screen.getByRole('button', { name: /add role/i }));
    fireEvent.change(screen.getByLabelText(/fields & domains/i), {
      target: { value: 'AI & Data Science' },
    });
    fireEvent.click(screen.getByRole('button', { name: /add field/i }));

    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledWith({
        job_types: ['internship', 'Co-op'],
        target_roles: ['ML Intern'],
        fields: ['AI & Data Science'],
      });
      expect(stepSpy).toHaveBeenCalledWith(5);
    });

    expect(
      await screen.findByRole('heading', { name: /where would you like to work\?/i }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/remote only/i));
    fireEvent.change(screen.getByLabelText(/preferred locations/i), {
      target: { value: 'Bengaluru' },
    });
    fireEvent.click(screen.getByRole('button', { name: /add location/i }));
    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledWith({
        remote_mode: 'remote',
        locations: ['Bengaluru'],
      });
      expect(stepSpy).toHaveBeenCalledWith(6);
    });
  });

  it('Step 6 displays source health badges, coverage note, toggles watchlist, and saves sources & watchlist', async () => {
    const sourcesSpy = vi.spyOn(apiModule, 'getSources').mockResolvedValue(makeSourcesResponse());
    const companiesSpy = vi
      .spyOn(apiModule, 'getCompanies')
      .mockResolvedValue(makeCompaniesResponse());
    const updateSourcesSpy = vi
      .spyOn(apiModule, 'updateEnabledSources')
      .mockResolvedValue({ enabled_sources: ['ats_greenhouse'] });
    const updateWatchlistSpy = vi
      .spyOn(apiModule, 'updateWatchlist')
      .mockResolvedValue({
        watchlist_company_ids: ['11111111-1111-4111-8111-111111111111'],
        muted_company_ids: [],
      });
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 6 }) }, ['/onboarding']);

    expect(
      await screen.findByRole('heading', { name: /job sources & company watchlist/i }),
    ).toBeInTheDocument();
    expect(sourcesSpy).toHaveBeenCalledTimes(1);
    expect(companiesSpy).toHaveBeenCalledWith({ q: undefined, status: 'verified', limit: 30 });

    expect(
      screen.getByText(/we search company career pages and job apis, not every site/i),
    ).toBeInTheDocument();
    expect(await screen.findByText('Healthy')).toBeInTheDocument();
    expect(screen.getByText('Degraded')).toBeInTheDocument();
    expect(screen.getByText('Down')).toBeInTheDocument();

    // Uncheck Lever so only Greenhouse stays selected
    fireEvent.click(screen.getByLabelText(/lever/i));

    // Follow Stripe
    const followButtons = await screen.findAllByRole('button', { name: /^follow$/i });
    fireEvent.click(followButtons[0]);
    expect(screen.getByRole('button', { name: /following/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    );

    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    await waitFor(() => {
      expect(updateSourcesSpy).toHaveBeenCalledWith(['ats_greenhouse']);
      expect(updateWatchlistSpy).toHaveBeenCalledWith({
        watchlist_company_ids: ['11111111-1111-4111-8111-111111111111'],
        muted_company_ids: [],
      });
      expect(stepSpy).toHaveBeenCalledWith(7);
    });
  });

  it('Step 7 validates negative stipend and saves valid filter preferences', async () => {
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockImplementation(async (patch) => makePreferences(patch));
    const stepSpy = vi.spyOn(apiModule, 'updateOnboardingStep');

    renderWithAuth(<OnboardingWizard />, { me: makeMe({ onboarding_step: 7 }) }, ['/onboarding']);

    await screen.findByRole('heading', { name: /fine-tune your filters/i });
    const stipendInput = screen.getByLabelText(/minimum monthly stipend/i);
    fireEvent.change(stipendInput, { target: { value: '-100' } });
    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Minimum monthly stipend must be 0 or higher, or left blank.',
    );
    expect(updatePrefsSpy).not.toHaveBeenCalled();

    fireEvent.change(stipendInput, { target: { value: '25000' } });
    fireEvent.change(screen.getByLabelText(/maximum posting age/i), { target: { value: '14' } });
    fireEvent.change(screen.getByLabelText(/minimum match score/i), { target: { value: '75' } });
    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledWith({
        include_keywords: [],
        exclude_keywords: [],
        exclude_companies: [],
        min_stipend: 25000,
        max_age_days: 14,
        min_quick_score: 75,
      });
      expect(stepSpy).toHaveBeenCalledWith(7);
    });
    expect(
      await screen.findByRole('heading', { name: /choose your digest schedule & activate/i }),
    ).toBeInTheDocument();
  });

  it('Step7Filters rejects out-of-range max_age_days and min_quick_score with role="alert"', () => {
    const onSaveAndNext = vi.fn().mockResolvedValue(undefined);
    const { rerender } = render(
      <Step7Filters
        preferences={makePreferences({ max_age_days: 400 })}
        saving={false}
        onSaveAndNext={onSaveAndNext}
        onBack={vi.fn()}
        onSkip={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Maximum job age must be between 1 and 365 days.',
    );
    expect(onSaveAndNext).not.toHaveBeenCalled();

    rerender(
      <Step7Filters
        key="score-invalid"
        preferences={makePreferences({ max_age_days: 7, min_quick_score: 120 })}
        saving={false}
        onSaveAndNext={onSaveAndNext}
        onBack={vi.fn()}
        onSkip={vi.fn().mockResolvedValue(undefined)}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /save & continue/i }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Minimum match score must be between 0 and 100.',
    );
    expect(onSaveAndNext).not.toHaveBeenCalled();
  });

  it('Step 8 enforces privacy consent, supports summary Edit jump, and activates agent -> /matches', async () => {
    vi.spyOn(apiModule, 'getProfile').mockResolvedValue(
      makeProfile({ headline: 'CS Senior', skills: ['Python', 'React'] }),
    );
    vi.spyOn(apiModule, 'getPreferences').mockResolvedValue(
      makePreferences({ target_roles: ['SWE Intern'], locations: ['Remote'] }),
    );
    const updatePrefsSpy = vi
      .spyOn(apiModule, 'updatePreferences')
      .mockResolvedValue(makePreferences({ digest_mode: 'morning' }));
    const completeSpy = vi.spyOn(apiModule, 'completeOnboarding').mockResolvedValue({
      status: 'active',
      onboarding_step: 8,
      privacy_accepted_at: '2026-12-10T04:00:00Z',
    });
    const refreshMe = vi.fn().mockResolvedValue(makeMe({ onboarding_step: 8 }));

    renderWithAuth(
      <Routes>
        <Route path="/onboarding" element={<OnboardingWizard />} />
        <Route path="/matches" element={<div>Matches Inbox Destination</div>} />
      </Routes>,
      { me: makeMe({ onboarding_step: 8 }), refreshMe },
      ['/onboarding'],
    );

    expect(
      await screen.findByRole('heading', { name: /choose your digest schedule & activate/i }),
    ).toBeInTheDocument();

    // Unchecked submit fails client-side
    fireEvent.click(screen.getByRole('button', { name: /activate agent/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Please accept the Privacy & Data Notice to activate your agent.',
    );
    expect(completeSpy).not.toHaveBeenCalled();

    // Summary Edit button jumps back to Step 3 (first Edit card is Profile)
    const editButtons = screen.getAllByRole('button', { name: /^edit$/i });
    expect(editButtons).toHaveLength(4);
    fireEvent.click(editButtons[0]);
    expect(await screen.findByRole('heading', { name: /review your profile/i })).toBeInTheDocument();

    // Jump back to Step 8 via step nav
    fireEvent.click(screen.getByRole('button', { name: /activate/i }));
    expect(
      await screen.findByRole('heading', { name: /choose your digest schedule & activate/i }),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/morning only/i));
    fireEvent.click(screen.getByLabelText(/i have read and accept the/i));
    fireEvent.click(screen.getByRole('button', { name: /activate agent/i }));

    await waitFor(() => {
      expect(updatePrefsSpy).toHaveBeenCalledWith({ digest_mode: 'morning' });
      expect(completeSpy).toHaveBeenCalledWith(true);
      expect(refreshMe).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText('Matches Inbox Destination')).toBeInTheDocument();
  });
});
