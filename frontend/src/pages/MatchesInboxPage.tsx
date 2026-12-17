import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  Bookmark,
  CheckCircle2,
  Clock,
  ExternalLink,
  Inbox,
  MapPin,
  Search,
  Sparkles,
  Zap,
} from 'lucide-react';
import { MatchDetailDrawer } from '../components/MatchDetailDrawer';
import { SkeletonCard } from '../components/SkeletonCard';
import { getMatches, getSources, updateMatchStatus } from '../lib/api';
import { getNextIstRunInfo } from '../lib/schedule';
import type {
  MatchDetail,
  MatchesQueryParams,
  MatchItem,
  MatchStatus,
  MatchStatusUpdateResponse,
  SourceItem,
} from '../types/api';

const PAGE_SIZE = 20;

const STATUS_OPTIONS: ReadonlyArray<{ value: '' | MatchStatus; label: string }> = [
  { value: '', label: 'All statuses' },
  { value: 'new', label: 'New' },
  { value: 'saved', label: 'Saved' },
  { value: 'applied', label: 'Applied' },
  { value: 'interviewing', label: 'Interviewing' },
  { value: 'offer', label: 'Offer' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'archived', label: 'Archived' },
] as const;

const SCORE_TYPE_OPTIONS: ReadonlyArray<{
  value: '' | 'ai' | 'quick';
  label: string;
}> = [
  { value: '', label: 'All match types' },
  { value: 'ai', label: 'AI-reviewed' },
  { value: 'quick', label: 'Quick Match' },
] as const;

const MIN_SCORE_OPTIONS: ReadonlyArray<{ value: number; label: string }> = [
  { value: 0, label: 'Any score' },
  { value: 50, label: '50+ score' },
  { value: 60, label: '60+ score' },
  { value: 70, label: '70+ score' },
  { value: 80, label: '80+ score' },
  { value: 90, label: '90+ score' },
] as const;

const DATE_RANGE_OPTIONS: ReadonlyArray<{ value: '' | number; label: string }> = [
  { value: '', label: 'Any time' },
  { value: 1, label: 'Last 24 hours' },
  { value: 3, label: 'Last 3 days' },
  { value: 7, label: 'Last 7 days' },
  { value: 14, label: 'Last 14 days' },
  { value: 30, label: 'Last 30 days' },
] as const;

const SORT_OPTIONS: ReadonlyArray<{ value: 'score' | 'date'; label: string }> = [
  { value: 'score', label: 'Highest score' },
  { value: 'date', label: 'Newest first' },
] as const;

const SOURCE_LABELS: Record<string, string> = {
  ats_greenhouse: 'Greenhouse',
  ats_lever: 'Lever',
  ats_ashby: 'Ashby',
  ats_smartrecruiters: 'SmartRecruiters',
  ats_recruitee: 'Recruitee',
  jsonld_careers: 'Company Careers',
  adzuna: 'Adzuna',
  remotive: 'Remotive',
  himalayas: 'Himalayas',
  curated_feeds: 'Curated Feed',
};

const STATUS_LABELS: Record<MatchStatus, string> = {
  new: 'New',
  saved: 'Saved',
  applied: 'Applied',
  interviewing: 'Interviewing',
  offer: 'Offer',
  rejected: 'Rejected',
  archived: 'Archived',
};

function formatSourceName(sourceKey: string): string {
  const mapped = SOURCE_LABELS[sourceKey];
  if (mapped) {
    return mapped;
  }
  return sourceKey
    .replace(/^ats_/, '')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function getSafeExternalUrl(raw: string | null | undefined): string | null {
  if (!raw || typeof raw !== 'string') {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function getScoreBadgeClasses(score: number): string {
  if (score >= 80) {
    return 'bg-[#eefcf8] text-[#006b5c] border-[#8df5df]';
  }
  if (score >= 70) {
    return 'bg-[#eef4ff] text-[#136299] border-[#cfe5ff]';
  }
  if (score >= 50) {
    return 'bg-[#fff7e6] text-[#8a5300] border-[#e8a94a]/50';
  }
  return 'bg-[#ffdad6]/60 text-[#93000a] border-[#d66b6b]/50';
}

function formatShortDate(iso: string | null | undefined): string {
  if (!iso) {
    return '';
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
  });
}

interface InboxDataState {
  items: MatchItem[];
  total: number;
  unreadCount: number;
}

interface TrackingSelection {
  matchId: string;
  ref?: string;
  nid?: string;
}

interface InFlightMatchPatch {
  seq: number;
  status?: MatchStatus;
  seen_at?: string | null;
  ai_score?: number | null;
  ai_reasoning?: string | null;
}

export function MatchesInboxPage() {
  const { id: routeMatchId } = useParams<{ id?: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const refParam = searchParams.get('ref') ?? undefined;
  const nidParam = searchParams.get('nid') ?? undefined;

  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(
    routeMatchId ?? null,
  );
  const [trackingForId, setTrackingForId] = useState<TrackingSelection | null>(
    () =>
      routeMatchId && (refParam || nidParam)
        ? { matchId: routeMatchId, ref: refParam, nid: nidParam }
        : null,
  );

  const [statusFilter, setStatusFilter] = useState<'' | MatchStatus>('');
  const [sourceFilter, setSourceFilter] = useState<string>('');
  const [scoreType, setScoreType] = useState<'' | 'ai' | 'quick'>('');
  const [minScore, setMinScore] = useState<number>(0);
  const [daysFilter, setDaysFilter] = useState<'' | number>('');
  const [sortBy, setSortBy] = useState<'score' | 'date'>('score');
  const [searchInput, setSearchInput] = useState<string>('');
  const [debouncedQuery, setDebouncedQuery] = useState<string>('');
  const [page, setPage] = useState<number>(1);

  const [availableSources, setAvailableSources] = useState<SourceItem[]>([]);
  const [inboxData, setInboxData] = useState<InboxDataState>({
    items: [],
    total: 0,
    unreadCount: 0,
  });
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({});
  const [reloadSeq, setReloadSeq] = useState<number>(0);

  const prevRouteMatchIdRef = useRef<string | undefined>(routeMatchId);
  const fetchSeqRef = useRef<number>(0);
  const inFlightPatchesRef = useRef<Map<string, InFlightMatchPatch>>(new Map());
  const pendingIdsRef = useRef<Set<string>>(new Set());
  const statusSeqRef = useRef<Map<string, number>>(new Map());
  const debouncedQueryRef = useRef<string>(debouncedQuery);
  debouncedQueryRef.current = debouncedQuery;

  useEffect(() => {
    const prevRouteMatchId = prevRouteMatchIdRef.current;
    prevRouteMatchIdRef.current = routeMatchId;

    if (!routeMatchId) {
      if (prevRouteMatchId) {
        setSelectedMatchId(null);
        setTrackingForId(null);
      }
      return;
    }
    setSelectedMatchId(routeMatchId);
    setTrackingForId(
      refParam || nidParam
        ? { matchId: routeMatchId, ref: refParam, nid: nidParam }
        : null,
    );
  }, [routeMatchId, refParam, nidParam]);

  useEffect(() => {
    if (searchInput === debouncedQueryRef.current) {
      return;
    }
    const timer = window.setTimeout(() => {
      if (searchInput === debouncedQueryRef.current) {
        return;
      }
      setDebouncedQuery(searchInput);
      setPage(1);
    }, 250);
    return () => {
      window.clearTimeout(timer);
    };
  }, [searchInput]);

  useEffect(() => {
    let cancelled = false;
    getSources()
      .then((res) => {
        if (!cancelled) {
          setAvailableSources(res.sources);
        }
      })
      .catch(() => {
        // Best-effort source labels; fall back to sources seen in loaded matches
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const mySeq = ++fetchSeqRef.current;
    setLoading(true);
    setError(null);

    const params: MatchesQueryParams = {
      status: statusFilter || undefined,
      source: sourceFilter || undefined,
      min_score: minScore > 0 ? minScore : undefined,
      q: debouncedQuery.trim() || undefined,
      days: daysFilter === '' ? undefined : daysFilter,
      score_type: scoreType || undefined,
      sort: sortBy,
      page,
      page_size: PAGE_SIZE,
    };

    getMatches(params)
      .then((res) => {
        if (cancelled) {
          return;
        }
        let unreadDelta = 0;
        const mergedItems = res.items.map((item) => {
          const patch = inFlightPatchesRef.current.get(item.id);
          if (!patch || patch.seq !== mySeq) {
            return item;
          }
          const nextSeenAt =
            patch.seen_at !== undefined ? patch.seen_at : item.seen_at;
          if (item.seen_at === null && nextSeenAt !== null) {
            unreadDelta -= 1;
          }
          return {
            ...item,
            status: patch.status ?? item.status,
            seen_at: nextSeenAt,
            ai_score:
              patch.ai_score !== undefined ? patch.ai_score : item.ai_score,
            ai_reasoning:
              patch.ai_reasoning !== undefined
                ? patch.ai_reasoning
                : item.ai_reasoning,
          };
        });
        for (const [id, patch] of inFlightPatchesRef.current.entries()) {
          if (patch.seq <= mySeq) {
            inFlightPatchesRef.current.delete(id);
          }
        }
        setInboxData({
          items: mergedItems,
          total: res.total,
          unreadCount: Math.max(0, res.unread_count + unreadDelta),
        });
        setLoading(false);
      })
      .catch(() => {
        if (cancelled) {
          return;
        }
        setError("Couldn't load your matches right now. Please try again.");
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [
    statusFilter,
    sourceFilter,
    minScore,
    debouncedQuery,
    daysFilter,
    scoreType,
    sortBy,
    page,
    reloadSeq,
  ]);

  const sourceOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const src of availableSources) {
      map.set(src.key, src.display_name || formatSourceName(src.key));
    }
    for (const item of inboxData.items) {
      const key = item.job.source_key;
      if (key && !map.has(key)) {
        map.set(key, formatSourceName(key));
      }
    }
    if (sourceFilter && !map.has(sourceFilter)) {
      map.set(sourceFilter, formatSourceName(sourceFilter));
    }
    return Array.from(map.entries()).map(([key, label]) => ({ key, label }));
  }, [availableSources, inboxData.items, sourceFilter]);

  const hasActiveFilters = Boolean(
    statusFilter ||
      sourceFilter ||
      scoreType ||
      minScore > 0 ||
      daysFilter !== '' ||
      searchInput.trim(),
  );

  const handleResetFilters = useCallback(() => {
    setStatusFilter('');
    setSourceFilter('');
    setScoreType('');
    setMinScore(0);
    setDaysFilter('');
    setSortBy('score');
    setSearchInput('');
    setDebouncedQuery('');
    setPage(1);
  }, []);

  const handleOpenMatch = useCallback((id: string) => {
    setTrackingForId(null);
    setSelectedMatchId(id);
  }, []);

  const handleCloseDrawer = useCallback(() => {
    setSelectedMatchId(null);
    setTrackingForId(null);
    if (routeMatchId || refParam || nidParam) {
      navigate('/matches', { replace: true });
    }
  }, [routeMatchId, refParam, nidParam, navigate]);

  const handleMatchLoaded = useCallback((detail: MatchDetail) => {
    const existing = inFlightPatchesRef.current.get(detail.id);
    inFlightPatchesRef.current.set(detail.id, {
      ...existing,
      seq: fetchSeqRef.current,
      status: detail.status,
      seen_at: detail.seen_at,
      ai_score: detail.ai_score,
      ai_reasoning: detail.ai_reasoning,
    });

    setInboxData((prev) => {
      let becameSeen = false;
      const nextItems = prev.items.map((item) => {
        if (item.id !== detail.id) {
          return item;
        }
        if (item.seen_at === null && detail.seen_at !== null) {
          becameSeen = true;
        }
        return {
          ...item,
          status: detail.status,
          seen_at: detail.seen_at,
          ai_score: detail.ai_score,
          ai_reasoning: detail.ai_reasoning,
        };
      });
      return {
        ...prev,
        items: nextItems,
        unreadCount: becameSeen
          ? Math.max(0, prev.unreadCount - 1)
          : prev.unreadCount,
      };
    });
  }, []);

  const applyStatusUpdate = useCallback(
    (updated: MatchStatusUpdateResponse) => {
      const existing = inFlightPatchesRef.current.get(updated.id);
      inFlightPatchesRef.current.set(updated.id, {
        ...existing,
        seq: fetchSeqRef.current,
        status: updated.status,
        seen_at: updated.seen_at ?? existing?.seen_at,
      });

      setInboxData((prev) => {
        let becameSeen = false;
        const nextItems = prev.items.map((item) => {
          if (item.id !== updated.id) {
            return item;
          }
          const nextSeenAt = updated.seen_at ?? item.seen_at;
          if (item.seen_at === null && nextSeenAt !== null) {
            becameSeen = true;
          }
          return {
            ...item,
            status: updated.status,
            seen_at: nextSeenAt,
          };
        });
        return {
          ...prev,
          items: nextItems,
          unreadCount: becameSeen
            ? Math.max(0, prev.unreadCount - 1)
            : prev.unreadCount,
        };
      });
    },
    [],
  );

  const handleDrawerStatusChanged = useCallback(
    (updated: MatchStatusUpdateResponse) => {
      statusSeqRef.current.set(
        updated.id,
        (statusSeqRef.current.get(updated.id) ?? 0) + 1,
      );
      if (pendingIdsRef.current.delete(updated.id)) {
        setPendingIds((prev) => {
          if (!prev[updated.id]) {
            return prev;
          }
          const next = { ...prev };
          delete next[updated.id];
          return next;
        });
      }
      applyStatusUpdate(updated);
    },
    [applyStatusUpdate],
  );

  const handleQuickStatus = useCallback(
    async (item: MatchItem, nextStatus: MatchStatus) => {
      if (pendingIdsRef.current.has(item.id) || item.status === nextStatus) {
        return;
      }
      const mySeq = (statusSeqRef.current.get(item.id) ?? 0) + 1;
      statusSeqRef.current.set(item.id, mySeq);
      pendingIdsRef.current.add(item.id);
      setActionError(null);
      setPendingIds((prev) => ({ ...prev, [item.id]: true }));
      try {
        const updated = await updateMatchStatus(item.id, nextStatus);
        if (statusSeqRef.current.get(item.id) !== mySeq) {
          return;
        }
        applyStatusUpdate(updated);
      } catch {
        if (statusSeqRef.current.get(item.id) !== mySeq) {
          return;
        }
        setActionError(
          `Couldn't update "${item.job.title}" to ${STATUS_LABELS[nextStatus]}. Please try again.`,
        );
      } finally {
        if (statusSeqRef.current.get(item.id) === mySeq) {
          pendingIdsRef.current.delete(item.id);
          setPendingIds((prev) => {
            const next = { ...prev };
            delete next[item.id];
            return next;
          });
        }
      }
    },
    [applyStatusUpdate],
  );

  const totalPages = Math.max(1, Math.ceil(inboxData.total / PAGE_SIZE));
  const istRun = getNextIstRunInfo();
  const activeTracking =
    selectedMatchId && trackingForId?.matchId === selectedMatchId
      ? { ref: trackingForId.ref, nid: trackingForId.nid }
      : undefined;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
              Matches Inbox
            </h1>
            {inboxData.unreadCount > 0 && (
              <span className="px-2.5 py-0.5 text-[11.5px] font-bold rounded-full bg-[#984623] text-white">
                {inboxData.unreadCount} unread
              </span>
            )}
          </div>
          <p className="text-[13px] text-[#4a6080]">
            Score-sorted internship opportunities matched to your profile and
            search preferences.
          </p>
        </div>

        <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#ffffff] border border-[#d4dde8] text-[12px] font-medium text-[#4a6080]">
          <Clock className="w-3.5 h-3.5 text-[#136299]" aria-hidden="true" />
          <span>
            Next run: <strong className="text-[#0f1c2b]">{istRun.nextLabel}</strong>{' '}
            ({istRun.countdown})
          </span>
        </div>
      </header>

      <section aria-label="Filter matches" className="toolbar-card !flex-col !items-stretch gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="search-input-group flex-1 min-w-[220px]">
            <Search className="search-icon w-4 h-4" aria-hidden="true" />
            <input
              type="search"
              aria-label="Search matches by role, company, or location"
              placeholder="Search role, company, or location..."
              value={searchInput}
              onChange={(event) => {
                setSearchInput(event.target.value);
              }}
            />
          </div>

          <div className="status-pill-group" role="group" aria-label="Filter by match scoring type">
            {SCORE_TYPE_OPTIONS.map((opt) => {
              const isActive = scoreType === opt.value;
              return (
                <button
                  key={opt.value || 'all'}
                  type="button"
                  aria-pressed={isActive}
                  onClick={() => {
                    setScoreType(opt.value);
                    setPage(1);
                  }}
                  className={`status-pill-btn ${isActive ? 'active' : ''}`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Filter by status"
            className="select-filter"
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value as '' | MatchStatus);
              setPage(1);
            }}
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.value || 'all'} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by platform"
            className="select-filter"
            value={sourceFilter}
            onChange={(event) => {
              setSourceFilter(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All platforms</option>
            {sourceOptions.map((src) => (
              <option key={src.key} value={src.key}>
                {src.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Minimum match score"
            className="select-filter"
            value={minScore}
            onChange={(event) => {
              setMinScore(Number(event.target.value));
              setPage(1);
            }}
          >
            {MIN_SCORE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by date range"
            className="select-filter"
            value={daysFilter === '' ? '' : String(daysFilter)}
            onChange={(event) => {
              const raw = event.target.value;
              setDaysFilter(raw ? Number(raw) : '');
              setPage(1);
            }}
          >
            {DATE_RANGE_OPTIONS.map((opt) => (
              <option key={String(opt.value)} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort matches"
            className="select-filter"
            value={sortBy}
            onChange={(event) => {
              setSortBy(event.target.value as 'score' | 'date');
              setPage(1);
            }}
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                Sort: {opt.label}
              </option>
            ))}
          </select>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={handleResetFilters}
              className="btn-secondary !py-1.5 !px-3 text-[12px]"
            >
              Reset filters
            </button>
          )}
        </div>
      </section>

      {actionError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 rounded-xl px-4 py-3 text-[13px] font-medium text-[#93000a]"
        >
          <span>{actionError}</span>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="text-[12px] font-bold underline cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {loading && <SkeletonCard variant="match" count={4} />}

      {!loading && error && (
        <div
          role="alert"
          className="bg-[#ffdad6]/50 border border-[#ba1a1a]/30 rounded-xl p-6 text-center space-y-3"
        >
          <div className="w-10 h-10 mx-auto rounded-full bg-[#ffdad6] flex items-center justify-center text-[#93000a]">
            <AlertCircle className="w-5 h-5" aria-hidden="true" />
          </div>
          <p className="text-[14px] font-medium text-[#93000a]">{error}</p>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setReloadSeq((seq) => seq + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !error && inboxData.items.length === 0 && (
        <div className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-8 text-center space-y-3 max-w-xl mx-auto">
          <div className="w-12 h-12 mx-auto rounded-full bg-[#e4efff] flex items-center justify-center text-[#136299]">
            <Inbox className="w-6 h-6" aria-hidden="true" />
          </div>
          <h2 className="text-[17px] font-bold text-[#0f1c2b]">
            {hasActiveFilters
              ? 'No matches fit these filters'
              : 'No matches in your inbox yet'}
          </h2>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">
            {hasActiveFilters
              ? 'Try widening your score, date range, or platform filters to see more roles.'
              : 'Your agent checks curated internship sources twice daily.'}
          </p>
          <p className="text-[12.5px] font-semibold text-[#136299]">
            Next matches arrive at 9:00 AM / 9:00 PM IST — {istRun.nextLabel} in{' '}
            {istRun.countdown}.
          </p>
          {hasActiveFilters && (
            <div className="pt-2">
              <button
                type="button"
                onClick={handleResetFilters}
                className="btn-secondary"
              >
                Reset filters
              </button>
            </div>
          )}
        </div>
      )}

      {!loading && !error && inboxData.items.length > 0 && (
        <>
          <div className="job-cards-grid">
            {inboxData.items.map((item) => {
              const displayScore = Math.round(item.ai_score ?? item.quick_score);
              const isAiReviewed = item.ai_score !== null;
              const isUnread = item.seen_at === null;
              const isBusy = Boolean(pendingIds[item.id]);
              const applyHref =
                getSafeExternalUrl(item.job.apply_url) ??
                getSafeExternalUrl(item.job.canonical_url);
              const dateLabel = formatShortDate(
                item.job.posted_at ?? item.created_at,
              );

              return (
                <article
                  key={item.id}
                  className={`job-card ${
                    isUnread ? '!border-[#5b9bd5] bg-[#ffffff]' : ''
                  }`}
                >
                  <div className="flex items-start justify-between gap-3 mb-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 mb-1.5">
                        {isUnread && (
                          <span
                            aria-label="Unread match"
                            className="inline-flex items-center gap-1 text-[11px] font-bold text-[#984623]"
                          >
                            <span
                              aria-hidden="true"
                              className="w-2 h-2 rounded-full bg-[#984623]"
                            />
                            Unread
                          </span>
                        )}
                        {isAiReviewed ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-[#eefcf8] text-[#006b5c] border border-[#8df5df]">
                            <Sparkles className="w-3 h-3" aria-hidden="true" />
                            AI-reviewed
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold bg-[#eef4ff] text-[#136299] border border-[#cfe5ff]">
                            <Zap className="w-3 h-3" aria-hidden="true" />
                            Quick Match
                          </span>
                        )}
                        {item.status !== 'new' && (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#f4f7fb] text-[#4a6080] border border-[#d4dde8]">
                            {STATUS_LABELS[item.status]}
                          </span>
                        )}
                      </div>

                      <h2 className="job-title">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleOpenMatch(item.id)}
                          className="text-left hover:underline cursor-pointer disabled:cursor-wait bg-transparent border-0 p-0 text-inherit font-inherit"
                        >
                          {item.job.title}
                        </button>
                      </h2>

                      <p className="job-meta flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="font-semibold text-[#0f1c2b]">
                          {item.job.company}
                        </span>
                        <span aria-hidden="true">•</span>
                        <span className="inline-flex items-center gap-1">
                          <MapPin className="w-3 h-3" aria-hidden="true" />
                          {item.job.location || 'Location not listed'}
                        </span>
                      </p>
                    </div>

                    <div
                      aria-label={`Match score ${displayScore}`}
                      className={`shrink-0 px-2.5 py-1 rounded-full border text-[13px] font-bold ${getScoreBadgeClasses(displayScore)}`}
                    >
                      {displayScore}
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-1.5 mb-3">
                    <span className="tag-badge">
                      {formatSourceName(item.job.source_key)}
                    </span>
                    {item.job.remote_flag === true && (
                      <span className="tag-badge !bg-[#eefcf8] !border-[#8df5df] !text-[#006b5c]">
                        Remote
                      </span>
                    )}
                    {item.job.job_type && (
                      <span className="tag-badge">{item.job.job_type}</span>
                    )}
                    {dateLabel && (
                      <span className="tag-badge">{dateLabel}</span>
                    )}
                    {item.key_matches.slice(0, 4).map((skill) => (
                      <span
                        key={skill}
                        className="tag-badge !bg-[#eef4ff] !border-[#cfe5ff] !text-[#136299]"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>

                  <p className="text-[12.5px] text-[#41474f] leading-relaxed line-clamp-2 mb-4">
                    {isAiReviewed && item.ai_reasoning?.trim()
                      ? item.ai_reasoning
                      : item.job_facts?.summary?.trim()
                        ? item.job_facts.summary
                        : isAiReviewed
                          ? `AI review scored this role at ${displayScore}/100 based on your profile.`
                          : 'Quick Match score based on your profile skills and search preferences.'}
                  </p>

                  <div className="mt-auto pt-3 border-t border-[#e4efff] flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleOpenMatch(item.id)}
                        className="btn-secondary !py-1.5 !px-3 text-[12px] disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        View details
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => {
                          const nextStatus: MatchStatus =
                            item.status === 'saved' ? 'new' : 'saved';
                          void handleQuickStatus(item, nextStatus);
                        }}
                        className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[12px] font-semibold border transition-colors cursor-pointer disabled:opacity-50 ${
                          item.status === 'saved'
                            ? 'bg-[#eef4ff] text-[#136299] border-[#5b9bd5]'
                            : 'bg-[#ffffff] text-[#4a6080] border-[#d4dde8] hover:bg-[#f4f7fb]'
                        }`}
                      >
                        <Bookmark className="w-3.5 h-3.5" aria-hidden="true" />
                        {item.status === 'saved' ? 'Saved' : 'Save'}
                      </button>
                      <button
                        type="button"
                        disabled={isBusy || item.status === 'applied'}
                        onClick={() => {
                          void handleQuickStatus(item, 'applied');
                        }}
                        className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-[12px] font-semibold border transition-colors cursor-pointer disabled:opacity-50 ${
                          item.status === 'applied'
                            ? 'bg-[#eefcf8] text-[#006b5c] border-[#8df5df]'
                            : 'bg-[#ffffff] text-[#4a6080] border-[#d4dde8] hover:bg-[#f4f7fb]'
                        }`}
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                        Applied
                      </button>
                    </div>

                    {applyHref && (
                      <a
                        href={applyHref}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn-primary !py-1.5 !px-3 text-[12px] no-underline"
                      >
                        Apply
                        <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                      </a>
                    )}
                  </div>
                </article>
              );
            })}
          </div>

          <nav
            aria-label="Matches pagination"
            className="flex flex-wrap items-center justify-between gap-3 pt-2"
          >
            <p className="text-[12.5px] text-[#4a6080]">
              Showing page <strong className="text-[#0f1c2b]">{page}</strong> of{' '}
              <strong className="text-[#0f1c2b]">{totalPages}</strong> (
              {inboxData.total} total)
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="btn-secondary !py-1.5 !px-3 text-[12.5px] disabled:opacity-50"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="btn-secondary !py-1.5 !px-3 text-[12.5px] disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </nav>
        </>
      )}

      <MatchDetailDrawer
        matchId={selectedMatchId}
        tracking={activeTracking}
        onClose={handleCloseDrawer}
        onMatchLoaded={handleMatchLoaded}
        onStatusChanged={handleDrawerStatusChanged}
      />
    </div>
  );
}
