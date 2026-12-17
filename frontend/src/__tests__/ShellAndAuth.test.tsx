import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { Session } from '@supabase/supabase-js';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AdminRoute } from '../components/AdminRoute';
import { Layout } from '../components/Layout';
import { NotificationDrawer } from '../components/NotificationDrawer';
import { ProtectedRoute } from '../components/ProtectedRoute';
import { SkeletonCard } from '../components/SkeletonCard';
import { AuthContext, type AuthContextValue } from '../context/authContextValue';
import * as apiModule from '../lib/api';
import * as supabaseModule from '../lib/supabase';
import { PrivacyPage } from '../pages/PrivacyPage';
import type { MeResponse, NotificationItem } from '../types/api';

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

function renderWithAuth(
  ui: React.ReactNode,
  authOverrides: Partial<AuthContextValue> = {},
  initialEntries: string[] = ['/matches'],
) {
  const authValue = makeAuthValue(authOverrides);
  const rendered = render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </AuthContext.Provider>,
  );
  return { ...rendered, authValue };
}

describe('api.ts and ApiError', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('constructs ApiError with status, code, detail, and message', () => {
    const err = new apiModule.ApiError(403, 'Invite required', 'invite_required', {
      code: 'invite_required',
    });
    expect(err).toBeInstanceOf(Error);
    expect(err).toBeInstanceOf(apiModule.ApiError);
    expect(err.status).toBe(403);
    expect(err.code).toBe('invite_required');
    expect(err.message).toBe('Invite required');
    expect(err.detail).toEqual({ code: 'invite_required' });
  });

  it('attaches Bearer token and parses structured FastAPI error details', async () => {
    vi.spyOn(supabaseModule, 'getAccessToken').mockResolvedValue('secret-bearer-token');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: {
            code: 'invite_required',
            message: 'An invite code is required to activate your account.',
          },
        }),
        {
          status: 403,
          headers: { 'Content-Type': 'application/json' },
        },
      ),
    );

    await expect(apiModule.getProfile()).rejects.toMatchObject({
      name: 'ApiError',
      status: 403,
      code: 'invite_required',
      message: 'An invite code is required to activate your account.',
    });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [, init] = fetchSpy.mock.calls[0];
    const headers = init?.headers as Headers;
    expect(headers.get('Authorization')).toBe('Bearer secret-bearer-token');
  });

  it('sends FormData without manual Content-Type on resume upload', async () => {
    vi.spyOn(supabaseModule, 'getAccessToken').mockResolvedValue('tok-123');
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          user_id: 'user-1',
          headline: 'CS Student',
          skills: ['Python'],
          education: [],
          experience: [],
          experience_level: 'intern',
          resume_hash: 'abc',
          has_resume: true,
          profile_digest: 'digest',
          updated_at: null,
          llm_structured: false,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    const file = new File(['%PDF-1.4'], 'resume.pdf', { type: 'application/pdf' });
    const res = await apiModule.uploadResume(file);
    expect(res.has_resume).toBe(true);

    const [, init] = fetchSpy.mock.calls[0];
    const headers = init?.headers as Headers;
    expect(init?.body).toBeInstanceOf(FormData);
    expect(headers.has('Content-Type')).toBe(false);
  });

  it('returns Blob on account export download', async () => {
    vi.spyOn(supabaseModule, 'getAccessToken').mockResolvedValue('tok-123');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ user: { id: 'user-1' } }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    const blob = await apiModule.downloadAccountExport();
    expect(blob).toBeInstanceOf(Blob);
    expect(blob.size).toBeGreaterThan(0);
  });
});

describe('ProtectedRoute and AdminRoute', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('redirects unauthenticated visitors to /login', () => {
    renderWithAuth(
      <Routes>
        <Route path="/login" element={<div>Login Gate</div>} />
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { session: null, me: null },
      ['/matches'],
    );
    expect(screen.getByText('Login Gate')).toBeInTheDocument();
  });

  it('redirects pending users to /login', () => {
    renderWithAuth(
      <Routes>
        <Route path="/login" element={<div>Invite Needed</div>} />
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { me: makeMe({ status: 'pending' }) },
      ['/matches'],
    );
    expect(screen.getByText('Invite Needed')).toBeInTheDocument();
  });

  it('shows Account Suspended screen for banned users with signOut action', () => {
    const { authValue } = renderWithAuth(
      <Routes>
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { me: makeMe({ status: 'banned' }) },
      ['/matches'],
    );
    expect(screen.getByText('Account Suspended')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /sign out/i }));
    expect(authValue.signOut).toHaveBeenCalledTimes(1);
  });

  it('shows transient connection retry screen when session exists without me', () => {
    const { authValue } = renderWithAuth(
      <Routes>
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { me: null, error: 'Could not reach the server to verify your account.' },
      ['/matches'],
    );
    expect(screen.getByText('Connection Issue')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /try again/i }));
    expect(authValue.refreshMe).toHaveBeenCalledTimes(1);
  });

  it('redirects incomplete onboarding to /onboarding and allows /onboarding route', () => {
    renderWithAuth(
      <Routes>
        <Route
          path="/onboarding"
          element={
            <ProtectedRoute requireOnboardingComplete={false}>
              <div>Onboarding Wizard</div>
            </ProtectedRoute>
          }
        />
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { me: makeMe({ onboarding_step: 3 }) },
      ['/matches'],
    );
    expect(screen.getByText('Onboarding Wizard')).toBeInTheDocument();
  });

  it('allows paused users through ProtectedRoute', () => {
    renderWithAuth(
      <Routes>
        <Route
          path="/matches"
          element={
            <ProtectedRoute>
              <div>Matches View</div>
            </ProtectedRoute>
          }
        />
      </Routes>,
      { me: makeMe({ status: 'paused', onboarding_step: 8 }) },
      ['/matches'],
    );
    expect(screen.getByText('Matches View')).toBeInTheDocument();
  });

  it('enforces admin role in AdminRoute', () => {
    renderWithAuth(
      <Routes>
        <Route path="/matches" element={<div>Matches View</div>} />
        <Route
          path="/admin"
          element={
            <AdminRoute>
              <div>Admin Console</div>
            </AdminRoute>
          }
        />
      </Routes>,
      { me: makeMe({ role: 'user' }) },
      ['/admin'],
    );
    expect(screen.getByText('Matches View')).toBeInTheDocument();

    renderWithAuth(
      <Routes>
        <Route path="/matches" element={<div>Matches View</div>} />
        <Route
          path="/admin"
          element={
            <AdminRoute>
              <div>Admin Console</div>
            </AdminRoute>
          }
        />
      </Routes>,
      { me: makeMe({ role: 'admin' }) },
      ['/admin'],
    );
    expect(screen.getByText('Admin Console')).toBeInTheDocument();
  });
});

describe('Cold-Light Shell components', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiModule, 'getNotifications').mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 2,
    });
  });

  it('renders Layout navigation, hides Admin for non-admins, and shows paused state', async () => {
    renderWithAuth(
      <Layout>
        <div>Inner Content</div>
      </Layout>,
      { me: makeMe({ role: 'user', status: 'paused' }) },
    );

    expect(screen.getByText('Inner Content')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: /matches/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('link', { name: /tracker/i }).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: /profile/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /sources/i })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^admin/i })).not.toBeInTheDocument();
    expect(screen.getByText('Agent Paused')).toBeInTheDocument();

    const menuBtn = screen.getByRole('button', { name: /open navigation menu/i });
    expect(menuBtn).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(menuBtn);
    expect(menuBtn).toHaveAttribute('aria-expanded', 'true');

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /notifications \(2 unread\)/i })).toBeInTheDocument();
    });
  });

  it('shows Admin link when user role is admin', () => {
    renderWithAuth(
      <Layout>
        <div>Dashboard</div>
      </Layout>,
      { me: makeMe({ role: 'admin' }) },
    );
    expect(screen.getByRole('link', { name: /admin/i })).toBeInTheDocument();
  });

  it('NotificationDrawer loads items, marks read on click, marks all read, and closes on Escape', async () => {
    const sampleItems: NotificationItem[] = [
      {
        id: 'notif-1',
        run_id: 'run-1',
        type: 'digest',
        channel: 'email',
        payload: { match_count: 3, match_ids: ['match-99'] },
        sent_at: '2026-12-09T03:35:00Z',
        read_at: null,
        clicked_at: null,
        status: 'sent',
      },
    ];

    vi.spyOn(apiModule, 'getNotifications').mockResolvedValue({
      items: sampleItems,
      total: 1,
      unread_count: 1,
    });
    const markReadSpy = vi.spyOn(apiModule, 'markNotificationRead').mockResolvedValue({
      id: 'notif-1',
      read_at: '2026-12-09T04:00:00Z',
    });
    const markAllSpy = vi.spyOn(apiModule, 'markAllNotificationsRead').mockResolvedValue({
      updated: 1,
    });

    const onClose = vi.fn();
    const onUnreadChange = vi.fn();

    const { unmount } = renderWithAuth(
      <Routes>
        <Route
          path="/matches"
          element={
            <NotificationDrawer
              isOpen={true}
              onClose={onClose}
              onUnreadCountChange={onUnreadChange}
            />
          }
        />
        <Route path="/matches/:id" element={<div>Match Detail Route</div>} />
      </Routes>,
      {},
      ['/matches'],
    );

    expect(await screen.findByText('3 new internship matches ready')).toBeInTheDocument();
    expect(onUnreadChange).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole('button', { name: /mark all read/i }));
    await waitFor(() => {
      expect(markAllSpy).toHaveBeenCalledTimes(1);
    });

    // Escape closes drawer
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);

    // Click unread notification navigates with digest tracking
    unmount();
    onClose.mockClear();
    renderWithAuth(
      <Routes>
        <Route
          path="/matches"
          element={
            <NotificationDrawer
              isOpen={true}
              onClose={onClose}
              onUnreadCountChange={onUnreadChange}
            />
          }
        />
        <Route path="/matches/:id" element={<div>Match Detail Route</div>} />
      </Routes>,
      {},
      ['/matches'],
    );

    const itemButton = await screen.findByText('3 new internship matches ready');
    fireEvent.click(itemButton);

    await waitFor(() => {
      expect(markReadSpy).toHaveBeenCalledWith('notif-1');
    });
    expect(await screen.findByText('Match Detail Route')).toBeInTheDocument();
  });

  it('NotificationDrawer renders plain-language empty state when empty', async () => {
    vi.spyOn(apiModule, 'getNotifications').mockResolvedValue({
      items: [],
      total: 0,
      unread_count: 0,
    });

    renderWithAuth(
      <NotificationDrawer isOpen={true} onClose={vi.fn()} />,
      {},
      ['/matches'],
    );

    expect(await screen.findByText("You're all caught up")).toBeInTheDocument();
  });

  it('SkeletonCard renders accessible status region across variants', () => {
    const { rerender } = render(<SkeletonCard variant="match" count={2} />);
    const status = screen.getByRole('status', { name: /loading content/i });
    expect(status).toHaveAttribute('aria-busy', 'true');

    rerender(<SkeletonCard variant="tracker" count={1} />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true');

    rerender(<SkeletonCard variant="panel" count={1} />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true');

    rerender(<SkeletonCard variant="list" count={2} />);
    expect(screen.getByRole('status')).toHaveAttribute('aria-busy', 'true');
  });

  it('PrivacyPage renders plain-language §10 data guarantees and auth-aware navigation', () => {
    renderWithAuth(<PrivacyPage />, { session: null, me: null }, ['/privacy']);
    expect(screen.getByRole('heading', { name: /privacy & data notice/i })).toBeInTheDocument();
    expect(screen.getByText(/permanently delete the PDF from disk immediately/i)).toBeInTheDocument();
    expect(screen.getByText(/automatically stripped/i)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to sign in/i })).toHaveAttribute('href', '/login');

    renderWithAuth(<PrivacyPage />, { me: makeMe() }, ['/privacy']);
    expect(screen.getByRole('link', { name: /go to matches/i })).toHaveAttribute('href', '/matches');
  });
});
