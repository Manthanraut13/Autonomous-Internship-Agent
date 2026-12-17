import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Archive,
  Bookmark,
  Briefcase,
  Calendar,
  CheckCircle2,
  ExternalLink,
  MapPin,
  Sparkles,
  X,
  XCircle,
  Zap,
} from 'lucide-react';
import { ApiError, getMatchDetail, updateMatchStatus } from '../lib/api';
import type { MatchDetail, MatchStatus, MatchStatusUpdateResponse } from '../types/api';
import { SkeletonCard } from './SkeletonCard';

export interface MatchDetailDrawerProps {
  matchId: string | null;
  tracking?: { ref?: string; nid?: string };
  onClose: () => void;
  onMatchLoaded?: (detail: MatchDetail) => void;
  onStatusChanged?: (updated: MatchStatusUpdateResponse) => void;
}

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

const QUICK_STATUS_ACTIONS: ReadonlyArray<{
  status: MatchStatus;
  label: string;
}> = [
  { status: 'saved', label: 'Save' },
  { status: 'applied', label: 'Applied' },
  { status: 'interviewing', label: 'Interviewing' },
  { status: 'offer', label: 'Offer' },
  { status: 'rejected', label: 'Reject' },
  { status: 'archived', label: 'Archive' },
] as const;

function formatSourceName(sourceKey: string | null | undefined): string {
  if (!sourceKey) {
    return '';
  }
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

function formatDateLabel(iso: string | null | undefined): string {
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
    year: 'numeric',
  });
}

function renderStatusIcon(status: MatchStatus) {
  switch (status) {
    case 'saved':
      return <Bookmark className="w-3.5 h-3.5" aria-hidden="true" />;
    case 'applied':
    case 'offer':
      return <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />;
    case 'rejected':
      return <XCircle className="w-3.5 h-3.5" aria-hidden="true" />;
    case 'archived':
      return <Archive className="w-3.5 h-3.5" aria-hidden="true" />;
    default:
      return <Briefcase className="w-3.5 h-3.5" aria-hidden="true" />;
  }
}

export function MatchDetailDrawer({
  matchId,
  tracking,
  onClose,
  onMatchLoaded,
  onStatusChanged,
}: MatchDetailDrawerProps) {
  const [detail, setDetail] = useState<MatchDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [updatingStatus, setUpdatingStatus] = useState<MatchStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [reloadSeq, setReloadSeq] = useState<number>(0);

  const onMatchLoadedRef = useRef(onMatchLoaded);
  onMatchLoadedRef.current = onMatchLoaded;
  const activeMatchIdRef = useRef<string | null>(matchId);
  activeMatchIdRef.current = matchId;
  const statusMutationSeqRef = useRef<number>(0);

  const trackingRef = tracking?.ref;
  const trackingNid = tracking?.nid;

  useEffect(() => {
    activeMatchIdRef.current = matchId;
    statusMutationSeqRef.current += 1;
    setDetail(null);
    setUpdatingStatus(null);
    setStatusError(null);
    return () => {
      activeMatchIdRef.current = null;
      statusMutationSeqRef.current += 1;
    };
  }, [matchId]);

  useEffect(() => {
    if (!matchId) {
      setDetail(null);
      setError(null);
      setStatusError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);
    setStatusError(null);

    const trackingPayload =
      trackingRef || trackingNid
        ? { ref: trackingRef, nid: trackingNid }
        : undefined;

    getMatchDetail(matchId, trackingPayload)
      .then((data) => {
        if (cancelled) {
          return;
        }
        setDetail(data);
        setLoading(false);
        onMatchLoadedRef.current?.(data);
      })
      .catch((err: unknown) => {
        if (cancelled) {
          return;
        }
        setDetail(null);
        setLoading(false);
        if (err instanceof ApiError && err.status === 404) {
          setError('This match could not be found.');
        } else {
          setError("Couldn't load match details right now. Please try again.");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [matchId, trackingRef, trackingNid, reloadSeq]);

  useEffect(() => {
    if (!matchId) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [matchId, onClose]);

  const handleRetry = useCallback(() => {
    setReloadSeq((seq) => seq + 1);
  }, []);

  const handleStatusUpdate = useCallback(
    async (nextStatus: MatchStatus) => {
      if (!detail || updatingStatus !== null || detail.status === nextStatus) {
        return;
      }
      const targetMatchId = detail.id;
      const mySeq = ++statusMutationSeqRef.current;
      setUpdatingStatus(nextStatus);
      setStatusError(null);
      try {
        const updated = await updateMatchStatus(targetMatchId, nextStatus);
        if (
          activeMatchIdRef.current !== targetMatchId ||
          statusMutationSeqRef.current !== mySeq
        ) {
          return;
        }
        setDetail((prev) =>
          prev && prev.id === updated.id
            ? {
                ...prev,
                status: updated.status,
                seen_at: updated.seen_at ?? prev.seen_at,
              }
            : prev,
        );
        onStatusChanged?.(updated);
      } catch {
        if (
          activeMatchIdRef.current !== targetMatchId ||
          statusMutationSeqRef.current !== mySeq
        ) {
          return;
        }
        setStatusError(
          `Couldn't update status to ${STATUS_LABELS[nextStatus]}. Please try again.`,
        );
      } finally {
        if (
          activeMatchIdRef.current === targetMatchId &&
          statusMutationSeqRef.current === mySeq
        ) {
          setUpdatingStatus(null);
        }
      }
    },
    [detail, updatingStatus, onStatusChanged],
  );

  if (!matchId) {
    return null;
  }

  const displayScore = detail
    ? Math.round(detail.ai_score ?? detail.quick_score)
    : 0;
  const isAiReviewed = detail ? detail.ai_score !== null : false;
  const rawDescription = detail?.job.description?.trim() ?? '';
  const isApplyLinkOnly = detail ? rawDescription.length < 40 : false;
  const applyHref = detail
    ? (getSafeExternalUrl(detail.job.apply_url) ??
      getSafeExternalUrl(detail.job.canonical_url))
    : null;
  const sourceOrCompany = detail
    ? formatSourceName(detail.job.source_key) || detail.job.company || 'Source'
    : 'Source';

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={onClose}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={
          detail ? `${detail.job.title} at ${detail.job.company}` : 'Match details'
        }
        className="drawer-panel !w-full sm:!w-[560px]"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-start justify-between gap-3 px-5 py-4 border-b border-[#d4dde8] bg-[#f4f7fb]">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#136299]">
                Match Details
              </span>
              {detail && (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-[#ffffff] border border-[#d4dde8] text-[#4a6080]">
                  Status: {STATUS_LABELS[detail.status]}
                </span>
              )}
            </div>
            {detail ? (
              <>
                <h2 className="text-[17px] font-bold text-[#0f1c2b] leading-snug">
                  {detail.job.title}
                </h2>
                <p className="text-[13px] font-medium text-[#4a6080]">
                  {detail.job.company}
                </p>
              </>
            ) : (
              <h2 className="text-[16px] font-bold text-[#0f1c2b]">
                Role Breakdown
              </h2>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close match details"
            className="p-1.5 rounded-md text-[#4a6080] hover:bg-[#e4efff] hover:text-[#0f1c2b] transition-colors cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading && <SkeletonCard variant="panel" count={1} />}

          {!loading && error && (
            <div
              role="alert"
              className="bg-[#ffdad6]/50 border border-[#ba1a1a]/30 rounded-xl p-5 text-center space-y-3"
            >
              <div className="w-9 h-9 mx-auto rounded-full bg-[#ffdad6] flex items-center justify-center text-[#93000a]">
                <AlertCircle className="w-5 h-5" aria-hidden="true" />
              </div>
              <p className="text-[13.5px] font-medium text-[#93000a]">{error}</p>
              <button
                type="button"
                className="btn-secondary"
                onClick={handleRetry}
              >
                Retry
              </button>
            </div>
          )}

          {!loading && !error && detail && (
            <>
              <div className="flex flex-wrap items-center gap-2 text-[12px] text-[#4a6080]">
                <span className="tag-badge">
                  <MapPin className="w-3.5 h-3.5 text-[#136299]" aria-hidden="true" />
                  {detail.job.location || 'Location not listed'}
                </span>
                {detail.job.remote_flag === true && (
                  <span className="tag-badge !bg-[#eefcf8] !border-[#8df5df] !text-[#006b5c]">
                    Remote
                  </span>
                )}
                {detail.job.job_type && (
                  <span className="tag-badge">
                    <Briefcase className="w-3.5 h-3.5" aria-hidden="true" />
                    {detail.job.job_type}
                  </span>
                )}
                <span className="tag-badge">
                  {formatSourceName(detail.job.source_key)}
                </span>
                {detail.job.posted_at && (
                  <span className="tag-badge">
                    <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                    Posted {formatDateLabel(detail.job.posted_at)}
                  </span>
                )}
              </div>

              <section
                aria-label="Match score and reasoning"
                className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isAiReviewed ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11.5px] font-bold bg-[#eefcf8] text-[#006b5c] border border-[#8df5df]">
                        <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                        AI-reviewed
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11.5px] font-bold bg-[#eef4ff] text-[#136299] border border-[#cfe5ff]">
                        <Zap className="w-3.5 h-3.5" aria-hidden="true" />
                        Quick Match
                      </span>
                    )}
                    <span className="text-[12px] text-[#4a6080]">
                      Quick score: {Math.round(detail.quick_score)}
                    </span>
                  </div>
                  <div
                    className={`px-3 py-1 rounded-full border text-[13px] font-bold ${getScoreBadgeClasses(displayScore)}`}
                  >
                    {displayScore} / 100
                  </div>
                </div>

                {isAiReviewed ? (
                  <p className="text-[13px] text-[#0f1c2b] leading-relaxed">
                    {detail.ai_reasoning && detail.ai_reasoning.trim()
                      ? detail.ai_reasoning
                      : `AI Review scored this role at ${displayScore}/100 based on your profile and search preferences.`}
                  </p>
                ) : (
                  <p className="text-[13px] text-[#41474f] leading-relaxed">
                    Quick Match — ranked at {displayScore}/100 using your skills, target
                    roles, and preferences without using your daily AI Review quota.
                  </p>
                )}
              </section>

              <section aria-label="Quick status actions" className="space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                    Update Status
                  </h3>
                  {updatingStatus && (
                    <span className="text-[11.5px] text-[#136299] font-medium">
                      Saving {STATUS_LABELS[updatingStatus]}...
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {QUICK_STATUS_ACTIONS.map((action) => {
                    const isActive = detail.status === action.status;
                    return (
                      <button
                        key={action.status}
                        type="button"
                        disabled={updatingStatus !== null}
                        aria-pressed={isActive}
                        onClick={() => {
                          void handleStatusUpdate(action.status);
                        }}
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[12.5px] font-semibold border transition-colors cursor-pointer disabled:opacity-60 ${
                          isActive
                            ? 'bg-[#136299] text-white border-[#136299]'
                            : 'bg-[#ffffff] text-[#0f1c2b] border-[#d4dde8] hover:bg-[#e4efff]'
                        }`}
                      >
                        {renderStatusIcon(action.status)}
                        {action.label}
                      </button>
                    );
                  })}
                </div>
                {statusError && (
                  <div
                    role="alert"
                    className="bg-[#ffdad6]/60 border border-[#ba1a1a]/30 rounded-lg px-3 py-2 text-[12.5px] text-[#93000a] font-medium"
                  >
                    {statusError}
                  </div>
                )}
              </section>

              <section aria-label="Matching skills" className="space-y-2">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                  Matching Skills
                </h3>
                {detail.key_matches.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {detail.key_matches.map((skill) => (
                      <span
                        key={skill}
                        className="tag-badge !bg-[#eef4ff] !border-[#cfe5ff] !text-[#136299]"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                ) : (
                  <p className="text-[12.5px] text-[#4a6080]">
                    No overlapping skills were extracted for this posting yet.
                  </p>
                )}
              </section>

              {detail.job_facts && (
                <section
                  aria-label="Structured job highlights"
                  className="bg-[#f8f9ff] border border-[#d4dde8] rounded-xl p-4 space-y-3"
                >
                  <h3 className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                    Role Highlights
                  </h3>
                  {detail.job_facts.summary && (
                    <p className="text-[13px] text-[#0f1c2b] leading-relaxed">
                      {detail.job_facts.summary}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-2 text-[12px]">
                    {detail.job_facts.seniority && (
                      <span className="tag-badge">
                        Level: {detail.job_facts.seniority}
                      </span>
                    )}
                    {detail.job_facts.domain && (
                      <span className="tag-badge">
                        Domain: {detail.job_facts.domain}
                      </span>
                    )}
                  </div>
                  {detail.job_facts.required_skills.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-[11.5px] font-semibold text-[#4a6080]">
                        Required skills
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {detail.job_facts.required_skills.map((skill) => (
                          <span key={skill} className="tag-badge">
                            {skill}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </section>
              )}

              <section aria-label="Job description" className="space-y-2">
                <h3 className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                  Job Description
                </h3>
                {isApplyLinkOnly ? (
                  <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-2">
                    <p className="text-[12.5px] font-bold text-[#0f1c2b]">
                      Apply link only
                    </p>
                    <p className="text-[12.5px] text-[#4a6080] leading-relaxed">
                      The source did not provide a full job description. Open the
                      external posting below to review complete responsibilities and
                      submit your application.
                    </p>
                    {rawDescription.length > 0 && (
                      <p className="text-[12.5px] text-[#41474f] whitespace-pre-wrap pt-1 border-t border-[#d4dde8]">
                        {rawDescription}
                      </p>
                    )}
                  </div>
                ) : (
                  <div className="bg-[#ffffff] border border-[#d4dde8] rounded-xl p-4 max-h-[320px] overflow-y-auto">
                    <p className="text-[13px] text-[#0f1c2b] leading-relaxed whitespace-pre-wrap">
                      {rawDescription}
                    </p>
                  </div>
                )}
              </section>
            </>
          )}
        </div>

        {detail && !loading && !error && (
          <footer className="px-5 py-4 border-t border-[#d4dde8] bg-[#f4f7fb] flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={onClose}
              className="btn-secondary"
            >
              Close
            </button>
            {applyHref ? (
              <a
                href={applyHref}
                target="_blank"
                rel="noopener noreferrer"
                className="btn-primary no-underline"
              >
                Apply on {sourceOrCompany}
                <ExternalLink className="w-4 h-4" aria-hidden="true" />
              </a>
            ) : (
              <span className="text-[12px] text-[#4a6080]">
                Direct apply link unavailable
              </span>
            )}
          </footer>
        )}
      </aside>
    </div>
  );
}
