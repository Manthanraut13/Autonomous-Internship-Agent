import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as apiModule from '../lib/api';
import { MatchesInboxPage } from '../pages/MatchesInboxPage';
import { TrackerPage } from '../pages/TrackerPage';
import type {
  MatchDetail,
  MatchesQueryParams,
  MatchesResponse,
  MatchItem,
  MatchStatus,
  SourcesResponse,
} from '../types/api';

function makeMatchItem(overrides: Partial<MatchItem> = {}): MatchItem {
  const id = overrides.id ?? 'match-1';
  return {
    id,
    job_id: `job-${id}`,
    quick_score: 76,
    ai_score: 88,
    ai_reasoning: 'Strong match on Python, FastAPI, and distributed systems coursework.',
    key_matches: ['Python', 'FastAPI', 'SQL'],
    status: 'new',
    seen_at: null,
    notified_at: '2026-12-10T03:35:00Z',
    created_at: '2026-12-10T03:30:00Z',
    job: {
      id: `job-${id}`,
      title: 'Backend Engineering Intern',
      company: 'Stripe',
      location: 'Bengaluru',
      remote_flag: false,
      job_type: 'Internship',
      canonical_url: 'https://stripe.com/jobs/backend-intern',
      apply_url: 'https://boards.greenhouse.io/stripe/jobs/123',
      source_key: 'ats_greenhouse',
      sources: ['ats_greenhouse'],
      posted_at: '2026-12-09T12:00:00Z',
      ...(overrides.job ?? {}),
    },
    job_facts: {
      required_skills: ['Python', 'SQL'],
      seniority: 'Intern',
      domain: 'Fintech',
      summary: 'Build scalable payment APIs.',
    },
    ...overrides,
  };
}

function makeMatchDetail(overrides: Partial<MatchDetail> = {}): MatchDetail {
  const base = makeMatchItem(overrides);
  return {
    ...base,
    job: {
      ...base.job,
      description:
        'Join our Core Payments infrastructure team to design resilient microservices, write automated integration tests, and ship production APIs.',
      sources: ['ats_greenhouse'],
      ...(overrides.job ?? {}),
    },
    job_facts: base.job_facts ?? null,
    ...overrides,
  };
}

function makeMatchesResponse(overrides: Partial<MatchesResponse> = {}): MatchesResponse {
  return {
    items: [],
    total: 0,
    page: 1,
    page_size: 20,
    unread_count: 0,
    next_run_eta: '2026-12-10T15:30:00Z',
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
        avg_yield: 15,
        last_success_at: '2026-12-10T03:30:00Z',
        company_count: 100,
      },
      {
        key: 'remotive',
        display_name: 'Remotive',
        kind: 'feed',
        globally_enabled: true,
        status: 'healthy',
        avg_yield: 10,
        last_success_at: '2026-12-10T03:30:00Z',
        company_count: 0,
      },
    ],
    enabled_sources: ['ats_greenhouse', 'remotive'],
  };
}

function renderWithRouter(
  ui: ReactNode,
  initialEntries: string[] = ['/matches'],
) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>,
  );
}

describe('MatchesInboxPage and MatchDetailDrawer', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiModule, 'getSources').mockResolvedValue(makeSourcesResponse());
  });

  it('shows loading skeletons, then renders AI-reviewed vs Quick Match cards with Unread badge, and retries on error', async () => {
    const aiCard = makeMatchItem({
      id: 'm-ai',
      quick_score: 74,
      ai_score: 91,
      seen_at: null,
      job: {
        title: 'Platform Engineering Intern',
        company: 'Stripe',
        location: 'Bengaluru',
        remote_flag: false,
        job_type: 'Internship',
        canonical_url: 'https://stripe.com/jobs/1',
        apply_url: 'https://stripe.com/jobs/1/apply',
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });
    const quickCard = makeMatchItem({
      id: 'm-quick',
      quick_score: 68,
      ai_score: null,
      ai_reasoning: null,
      seen_at: '2026-12-10T04:00:00Z',
      status: 'saved',
      job: {
        title: 'Frontend Product Intern',
        company: 'Linear',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'https://linear.app/careers/1',
        apply_url: null,
        source_key: 'remotive',
        posted_at: '2026-12-09T00:00:00Z',
      },
    });

    const getMatchesSpy = vi
      .spyOn(apiModule, 'getMatches')
      .mockRejectedValueOnce(new Error('Server timeout'))
      .mockResolvedValueOnce(
        makeMatchesResponse({
          items: [aiCard, quickCard],
          total: 2,
          unread_count: 1,
        }),
      );

    renderWithRouter(<MatchesInboxPage />);

    expect(screen.getByRole('status', { name: /loading content/i })).toHaveAttribute(
      'aria-busy',
      'true',
    );

    expect(
      await screen.findByText("Couldn't load your matches right now. Please try again."),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /retry/i }));

    expect(await screen.findByText('Platform Engineering Intern')).toBeInTheDocument();
    expect(screen.getByText('Frontend Product Intern')).toBeInTheDocument();
    expect(getMatchesSpy).toHaveBeenCalledTimes(2);

    expect(screen.getByText('1 unread')).toBeInTheDocument();
    expect(screen.getByLabelText('Unread match')).toBeInTheDocument();
    expect(screen.getAllByText('AI-reviewed').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('Quick Match').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText('Match score 91')).toHaveTextContent('91');
    expect(screen.getByLabelText('Match score 68')).toHaveTextContent('68');
  });

  it('renders next-run IST countdown when empty without filters, and Reset filters when empty with filters', async () => {
    const getMatchesSpy = vi
      .spyOn(apiModule, 'getMatches')
      .mockResolvedValue(makeMatchesResponse());

    renderWithRouter(<MatchesInboxPage />);

    expect(await screen.findByText('No matches in your inbox yet')).toBeInTheDocument();
    expect(
      screen.getByText(/next matches arrive at 9:00 AM \/ 9:00 PM IST/i),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Filter by status'), {
      target: { value: 'applied' },
    });

    expect(await screen.findByText('No matches fit these filters')).toBeInTheDocument();
    const resetButtons = screen.getAllByRole('button', { name: /reset filters/i });
    fireEvent.click(resetButtons[resetButtons.length - 1]);

    await waitFor(() => {
      const lastCall = getMatchesSpy.mock.calls[getMatchesSpy.mock.calls.length - 1]?.[0];
      expect(lastCall?.status).toBeUndefined();
    });
    expect(await screen.findByText('No matches in your inbox yet')).toBeInTheDocument();
  });

  it('passes filter, debounced search, sort, and pagination params to getMatches', async () => {
    const getMatchesSpy = vi
      .spyOn(apiModule, 'getMatches')
      .mockImplementation(async (params?: MatchesQueryParams) =>
        makeMatchesResponse({
          items: [makeMatchItem({ id: `m-page-${params?.page ?? 1}` })],
          total: 35,
          page: params?.page ?? 1,
          page_size: 20,
          unread_count: 1,
        }),
      );

    renderWithRouter(<MatchesInboxPage />);
    await screen.findByText('Backend Engineering Intern');

    fireEvent.change(screen.getByLabelText('Filter by status'), {
      target: { value: 'saved' },
    });
    fireEvent.change(screen.getByLabelText('Filter by platform'), {
      target: { value: 'ats_greenhouse' },
    });
    fireEvent.click(screen.getByRole('button', { name: /^ai-reviewed$/i }));
    fireEvent.change(screen.getByLabelText('Minimum match score'), {
      target: { value: '80' },
    });
    fireEvent.change(screen.getByLabelText('Filter by date range'), {
      target: { value: '7' },
    });
    fireEvent.change(screen.getByLabelText('Sort matches'), {
      target: { value: 'date' },
    });

    await waitFor(() => {
      const lastCall = getMatchesSpy.mock.calls[getMatchesSpy.mock.calls.length - 1]?.[0];
      expect(lastCall).toMatchObject({
        status: 'saved',
        source: 'ats_greenhouse',
        score_type: 'ai',
        min_score: 80,
        days: 7,
        sort: 'date',
        page: 1,
        page_size: 20,
      });
    });

    // Debounced 250ms search query
    fireEvent.change(
      screen.getByLabelText('Search matches by role, company, or location'),
      { target: { value: 'distributed' } },
    );

    await waitFor(
      () => {
        const lastCall = getMatchesSpy.mock.calls[getMatchesSpy.mock.calls.length - 1]?.[0];
        expect(lastCall?.q).toBe('distributed');
      },
      { timeout: 1500 },
    );

    // Pagination Next -> Previous
    fireEvent.click(screen.getByRole('button', { name: /^next$/i }));
    await waitFor(() => {
      const lastCall = getMatchesSpy.mock.calls[getMatchesSpy.mock.calls.length - 1]?.[0];
      expect(lastCall?.page).toBe(2);
    });

    fireEvent.click(screen.getByRole('button', { name: /^previous$/i }));
    await waitFor(() => {
      const lastCall = getMatchesSpy.mock.calls[getMatchesSpy.mock.calls.length - 1]?.[0];
      expect(lastCall?.page).toBe(1);
    });
  });

  it('deep-links /matches/:id?ref=digest&nid=... into MatchDetailDrawer, decrements unread, shows Apply link only for short descriptions, and updates status', async () => {
    const unreadCard = makeMatchItem({
      id: 'match-deep',
      seen_at: null,
      status: 'new',
      job: {
        title: 'Systems Intern',
        company: 'Cloudflare',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'https://cloudflare.com/careers/1',
        apply_url: 'https://boards.greenhouse.io/cloudflare/jobs/99',
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T01:00:00Z',
      },
    });

    vi.spyOn(apiModule, 'getMatches').mockResolvedValue(
      makeMatchesResponse({
        items: [unreadCard],
        total: 1,
        unread_count: 1,
      }),
    );

    const detailSpy = vi.spyOn(apiModule, 'getMatchDetail').mockResolvedValue(
      makeMatchDetail({
        id: 'match-deep',
        seen_at: '2026-12-10T05:00:00Z',
        status: 'new',
        job: {
          id: 'job-match-deep',
          title: 'Systems Intern',
          company: 'Cloudflare',
          location: 'Remote',
          remote_flag: true,
          job_type: 'Internship',
          canonical_url: 'https://cloudflare.com/careers/1',
          apply_url: 'https://boards.greenhouse.io/cloudflare/jobs/99',
          source_key: 'ats_greenhouse',
          sources: ['ats_greenhouse'],
          posted_at: '2026-12-10T01:00:00Z',
          description: 'Short summary under 40 chars.',
        },
      }),
    );

    const updateStatusSpy = vi
      .spyOn(apiModule, 'updateMatchStatus')
      .mockResolvedValue({
        id: 'match-deep',
        status: 'interviewing',
        seen_at: '2026-12-10T05:00:00Z',
      });

    renderWithRouter(
      <Routes>
        <Route path="/matches" element={<MatchesInboxPage />} />
        <Route path="/matches/:id" element={<MatchesInboxPage />} />
      </Routes>,
      ['/matches/match-deep?ref=digest&nid=notif-123'],
    );

    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith('match-deep', {
        ref: 'digest',
        nid: 'notif-123',
      });
    });

    const dialog = await screen.findByRole('dialog', {
      name: /systems intern at cloudflare/i,
    });
    expect(within(dialog).getByText('Apply link only')).toBeInTheDocument();

    const applyLink = within(dialog).getByRole('link', { name: /apply on greenhouse/i });
    expect(applyLink).toHaveAttribute('href', 'https://boards.greenhouse.io/cloudflare/jobs/99');
    expect(applyLink).toHaveAttribute('target', '_blank');
    expect(applyLink).toHaveAttribute('rel', 'noopener noreferrer');

    // Unread count should have decremented to 0 once seen_at became non-null
    await waitFor(() => {
      expect(screen.queryByText('1 unread')).not.toBeInTheDocument();
    });

    // Quick status inside drawer updates status
    fireEvent.click(within(dialog).getByRole('button', { name: /^interviewing$/i }));
    await waitFor(() => {
      expect(updateStatusSpy).toHaveBeenCalledWith('match-deep', 'interviewing');
    });

    // Escape closes drawer
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
  });

  it('shows error alert with Dismiss when inbox quick-status update fails and blocks unsafe apply URLs in drawer', async () => {
    const item = makeMatchItem({
      id: 'match-unsafe',
      seen_at: '2026-12-10T04:00:00Z',
      job: {
        title: 'Security Intern',
        company: 'Acme',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'javascript:alert(1)',
        apply_url: 'javascript:alert(1)',
        source_key: 'remotive',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });

    vi.spyOn(apiModule, 'getMatches').mockResolvedValue(
      makeMatchesResponse({ items: [item], total: 1 }),
    );
    vi.spyOn(apiModule, 'updateMatchStatus').mockRejectedValueOnce(new Error('DB error'));
    vi.spyOn(apiModule, 'getMatchDetail').mockResolvedValue(
      makeMatchDetail({
        id: 'match-unsafe',
        job: {
          ...item.job,
          description:
            'Full detailed security internship description well over forty characters long for verification.',
          sources: ['remotive'],
        },
      }),
    );

    renderWithRouter(<MatchesInboxPage />);
    await screen.findByText('Security Intern');

    fireEvent.click(screen.getByRole('button', { name: /^save$/i }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Couldn\'t update "Security Intern" to Saved. Please try again.');

    fireEvent.click(within(alert).getByRole('button', { name: /dismiss/i }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /view details/i }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Direct apply link unavailable')).toBeInTheDocument();
    expect(within(dialog).queryByRole('link', { name: /apply on/i })).not.toBeInTheDocument();
  });
});

describe('TrackerPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('issues 6 status queries, renders 6 Kanban columns, and filters columns via pills', async () => {
    const savedItem = makeMatchItem({
      id: 't-saved',
      status: 'saved',
      job: {
        title: 'ML Intern',
        company: 'Anthropic',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'https://anthropic.com/jobs/1',
        apply_url: null,
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });
    const appliedItem = makeMatchItem({
      id: 't-applied',
      status: 'applied',
      job: {
        title: 'Backend Intern',
        company: 'Stripe',
        location: 'Bengaluru',
        remote_flag: false,
        job_type: 'Internship',
        canonical_url: 'https://stripe.com/jobs/2',
        apply_url: null,
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });

    const getMatchesSpy = vi
      .spyOn(apiModule, 'getMatches')
      .mockImplementation(async (params?: MatchesQueryParams) => {
        if (params?.status === 'saved') {
          return makeMatchesResponse({ items: [savedItem], total: 1 });
        }
        if (params?.status === 'applied') {
          return makeMatchesResponse({ items: [appliedItem], total: 1 });
        }
        return makeMatchesResponse();
      });

    renderWithRouter(<TrackerPage />, ['/tracker']);

    expect(await screen.findByText('ML Intern')).toBeInTheDocument();
    expect(screen.getByText('Backend Intern')).toBeInTheDocument();

    const queriedStatuses = getMatchesSpy.mock.calls.map((c) => c[0]?.status);
    expect(queriedStatuses).toEqual([
      'saved',
      'applied',
      'interviewing',
      'offer',
      'rejected',
      'archived',
    ]);

    expect(screen.getByRole('region', { name: 'Saved column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Applied column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Interviewing column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Offer column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Rejected column' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Archived column' })).toBeInTheDocument();
    expect(screen.getByText('2 tracked roles')).toBeInTheDocument();

    // Column filter pill narrows visible column
    fireEvent.click(screen.getByRole('button', { name: /applied \(1\)/i }));
    expect(screen.getByRole('region', { name: 'Applied column' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Saved column' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /all \(2\)/i }));
    expect(screen.getByRole('region', { name: 'Saved column' })).toBeInTheDocument();
  });

  it('renders empty state with link to /matches when board has no tracked roles', async () => {
    vi.spyOn(apiModule, 'getMatches').mockResolvedValue(makeMatchesResponse());

    renderWithRouter(<TrackerPage />, ['/tracker']);

    expect(await screen.findByText('No tracked applications yet')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /go to matches inbox/i })).toHaveAttribute(
      'href',
      '/matches',
    );
  });

  it('optimistically moves card via accessible <select> and rolls back with Dismiss alert on API failure', async () => {
    const savedItem = makeMatchItem({
      id: 't-1',
      status: 'saved',
      job: {
        title: 'Cloud Intern',
        company: 'Vercel',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'https://vercel.com/jobs/1',
        apply_url: null,
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });

    vi.spyOn(apiModule, 'getMatches').mockImplementation(async (params?: MatchesQueryParams) =>
      params?.status === 'saved'
        ? makeMatchesResponse({ items: [savedItem], total: 1 })
        : makeMatchesResponse(),
    );

    const updateSpy = vi
      .spyOn(apiModule, 'updateMatchStatus')
      .mockResolvedValueOnce({
        id: 't-1',
        status: 'interviewing',
        seen_at: '2026-12-10T04:00:00Z',
      })
      .mockRejectedValueOnce(new Error('Update failed'));

    renderWithRouter(<TrackerPage />, ['/tracker']);
    await screen.findByText('Cloud Intern');

    // Happy-path move: saved -> interviewing
    const statusSelect = screen.getByLabelText('Status for Cloud Intern');
    fireEvent.change(statusSelect, { target: { value: 'interviewing' } });

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith('t-1', 'interviewing');
    });
    const interviewingCol = screen.getByRole('region', { name: 'Interviewing column' });
    expect(within(interviewingCol).getByText('Cloud Intern')).toBeInTheDocument();

    // Failure rollback: interviewing -> offer rejects, restores card to Interviewing
    fireEvent.change(screen.getByLabelText('Status for Cloud Intern'), {
      target: { value: 'offer' },
    });

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(
      'Couldn\'t move "Cloud Intern" to Offer. Your board was restored — please try again.',
    );
    expect(within(interviewingCol).getByText('Cloud Intern')).toBeInTheDocument();

    fireEvent.click(within(alert).getByRole('button', { name: /dismiss/i }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('opens MatchDetailDrawer from card Details button and syncs status changes back to the board', async () => {
    const item = makeMatchItem({
      id: 't-drawer',
      status: 'saved',
      job: {
        title: 'Data Science Intern',
        company: 'Databricks',
        location: 'Remote',
        remote_flag: true,
        job_type: 'Internship',
        canonical_url: 'https://databricks.com/jobs/1',
        apply_url: 'https://databricks.com/jobs/1/apply',
        source_key: 'ats_greenhouse',
        posted_at: '2026-12-10T00:00:00Z',
      },
    });

    vi.spyOn(apiModule, 'getMatches').mockImplementation(async (params?: MatchesQueryParams) =>
      params?.status === 'saved'
        ? makeMatchesResponse({ items: [item], total: 1 })
        : makeMatchesResponse(),
    );
    vi.spyOn(apiModule, 'getMatchDetail').mockResolvedValue(
      makeMatchDetail({
        id: 't-drawer',
        status: 'saved',
        job: {
          ...item.job,
          description:
            'Work with Apache Spark and lakehouse teams on real-time analytics pipelines and ML evaluation.',
          sources: ['ats_greenhouse'],
        },
      }),
    );
    vi.spyOn(apiModule, 'updateMatchStatus').mockResolvedValue({
      id: 't-drawer',
      status: 'offer' as MatchStatus,
      seen_at: '2026-12-10T05:00:00Z',
    });

    renderWithRouter(<TrackerPage />, ['/tracker']);
    await screen.findByText('Data Science Intern');

    fireEvent.click(screen.getByRole('button', { name: /^details$/i }));
    const dialog = await screen.findByRole('dialog', {
      name: /data science intern at databricks/i,
    });

    fireEvent.click(within(dialog).getByRole('button', { name: /^offer$/i }));

    await waitFor(() => {
      const offerCol = screen.getByRole('region', { name: 'Offer column' });
      expect(within(offerCol).getByText('Data Science Intern')).toBeInTheDocument();
    });
  });

  it('shows load error and retries 6-column fetch on Retry click', async () => {
    const getMatchesSpy = vi
      .spyOn(apiModule, 'getMatches')
      .mockRejectedValueOnce(new Error('Network error'))
      .mockResolvedValue(makeMatchesResponse());

    renderWithRouter(<TrackerPage />, ['/tracker']);

    expect(
      await screen.findByText("Couldn't load your application tracker right now. Please try again."),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /retry/i }));
    expect(await screen.findByText('No tracked applications yet')).toBeInTheDocument();
    expect(getMatchesSpy.mock.calls.length).toBeGreaterThanOrEqual(7);
  });
});
