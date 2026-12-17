import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  Info,
  RefreshCw,
  Search,
} from 'lucide-react';
import { SkeletonCard } from '../../components/SkeletonCard';
import { ApiError, getCompanies, getSources } from '../../lib/api';
import type { CompanyItem, SourceItem } from '../../types/api';
import { SOURCE_KIND_LABELS } from './wizardConstants';

export interface Step6SourcesWatchlistProps {
  initialEnabledSources: string[];
  initialWatchlistIds: string[];
  initialMutedIds: string[];
  saving: boolean;
  onSaveAndNext: (patch: {
    enabled_sources: string[];
    watchlist_company_ids: string[];
    muted_company_ids: string[];
  }) => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

function healthBadgeStyle(status: string): { label: string; className: string } {
  if (status === 'healthy') {
    return {
      label: 'Healthy',
      className: 'bg-[#8df5df]/50 text-[#005045] border-[#006b5c]/25',
    };
  }
  if (status === 'degraded') {
    return {
      label: 'Degraded',
      className: 'bg-[#fef3c7] text-[#984623] border-[#e8a94a]/40',
    };
  }
  return {
    label: 'Down',
    className: 'bg-[#ffdad6] text-[#93000a] border-[#ba1a1a]/30',
  };
}

export function Step6SourcesWatchlist({
  initialEnabledSources,
  initialWatchlistIds,
  initialMutedIds,
  saving,
  onSaveAndNext,
  onBack,
  onSkip,
}: Step6SourcesWatchlistProps) {
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [loadingSources, setLoadingSources] = useState(true);
  const [sourcesError, setSourcesError] = useState<string | null>(null);

  const [enabledSources, setEnabledSources] = useState<string[]>(initialEnabledSources);
  const userToggledSourcesRef = useRef(false);

  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [loadingCompanies, setLoadingCompanies] = useState(true);
  const [companiesError, setCompaniesError] = useState<string | null>(null);
  const [companyQuery, setCompanyQuery] = useState('');
  const [watchlistIds, setWatchlistIds] = useState<string[]>(initialWatchlistIds);

  const loadSources = useCallback(async () => {
    setLoadingSources(true);
    setSourcesError(null);
    try {
      const res = await getSources();
      setSources(res.sources);
      if (!userToggledSourcesRef.current) {
        const currentSelected =
          initialEnabledSources.length > 0 ? initialEnabledSources : res.enabled_sources;
        if (currentSelected.length > 0) {
          setEnabledSources(currentSelected);
        } else {
          const healthyDefaults = res.sources
            .filter((src) => src.globally_enabled && src.status !== 'down')
            .map((src) => src.key);
          setEnabledSources(healthyDefaults);
        }
      }
    } catch (err) {
      setSourcesError(
        err instanceof ApiError && err.message
          ? err.message
          : 'Could not load job sources right now.',
      );
    } finally {
      setLoadingSources(false);
    }
  }, [initialEnabledSources]);

  const loadCompanies = useCallback(async (queryText: string) => {
    setLoadingCompanies(true);
    setCompaniesError(null);
    try {
      const res = await getCompanies({
        q: queryText.trim() || undefined,
        status: 'verified',
        limit: 30,
      });
      setCompanies(res.items);
    } catch (err) {
      setCompaniesError(
        err instanceof ApiError && err.message
          ? err.message
          : 'Could not load verified companies right now.',
      );
    } finally {
      setLoadingCompanies(false);
    }
  }, []);

  useEffect(() => {
    void loadSources();
    void loadCompanies('');
  }, [loadSources, loadCompanies]);

  const toggleSource = (key: string) => {
    userToggledSourcesRef.current = true;
    setEnabledSources((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    );
  };

  const selectHealthySources = () => {
    userToggledSourcesRef.current = true;
    setEnabledSources(
      sources
        .filter((src) => src.globally_enabled && src.status !== 'down')
        .map((src) => src.key),
    );
  };

  const clearSources = () => {
    userToggledSourcesRef.current = true;
    setEnabledSources([]);
  };

  const toggleWatchlist = (companyId: string) => {
    setWatchlistIds((prev) =>
      prev.includes(companyId)
        ? prev.filter((id) => id !== companyId)
        : [...prev, companyId],
    );
  };

  const handleSearchKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      void loadCompanies(companyQuery);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void onSaveAndNext({
      enabled_sources: enabledSources,
      watchlist_company_ids: watchlistIds,
      muted_company_ids: initialMutedIds,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Job sources &amp; company watchlist
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Choose which job sources your agent scans and optionally follow specific companies to
          keep an eye on their openings.
        </p>
      </header>

      <div className="bg-[#eef4ff] border border-[#c5d7ee] rounded-xl p-4 flex items-start gap-3">
        <Info className="w-4 h-4 text-[#136299] shrink-0 mt-0.5" aria-hidden="true" />
        <p className="text-[12.5px] text-[#0f1c2b] leading-relaxed">
          <strong>Coverage note:</strong> We search company career pages and job APIs, not every
          site. Some large employers using closed recruiting portals may not appear automatically.
        </p>
      </div>

      <section aria-label="Job sources" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-bold text-[#0f1c2b]">Job sources</h3>
            <p className="text-[12px] text-[#4a6080]">
              Healthy sources are selected for you by default.
            </p>
          </div>

          {sources.length > 0 && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={selectHealthySources}
                className="btn-secondary text-[12px] py-1.5 px-3"
              >
                Select healthy
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={clearSources}
                className="btn-secondary text-[12px] py-1.5 px-3"
              >
                Clear
              </button>
            </div>
          )}
        </div>

        {loadingSources ? (
          <SkeletonCard variant="list" count={3} />
        ) : sourcesError ? (
          <div
            role="alert"
            className="bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-[13px]"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-[#ba1a1a]" aria-hidden="true" />
              <span>{sourcesError}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                void loadSources();
              }}
              className="btn-secondary text-[12px] py-1.5 px-3"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              Retry
            </button>
          </div>
        ) : sources.length === 0 ? (
          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 text-[13px] text-[#4a6080]">
            No job sources are configured yet. You can continue and enable sources later.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {sources.map((src) => {
              const checked = enabledSources.includes(src.key);
              const badge = healthBadgeStyle(src.status);
              const kindLabel = SOURCE_KIND_LABELS[src.kind] ?? src.kind;
              return (
                <label
                  key={src.key}
                  className={`flex items-start gap-3 p-3.5 rounded-xl border cursor-pointer transition-colors ${
                    checked
                      ? 'bg-[#eef4ff] border-[#136299]'
                      : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={saving}
                    onChange={() => toggleSource(src.key)}
                    className="mt-0.5 accent-[#136299]"
                  />
                  <div className="flex-1 min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span className="text-[13px] font-bold text-[#0f1c2b] truncate">
                        {src.display_name}
                      </span>
                      <span
                        className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${badge.className}`}
                      >
                        {badge.label}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-[11.5px] text-[#4a6080]">
                      <span>{kindLabel}</span>
                      {src.company_count > 0 && (
                        <span>&middot; {src.company_count} companies tracked</span>
                      )}
                    </div>
                  </div>
                </label>
              );
            })}
          </div>
        )}
      </section>

      <section aria-label="Starter company watchlist" className="space-y-3 pt-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-bold text-[#0f1c2b]">
              Starter company watchlist (optional)
            </h3>
            <p className="text-[12px] text-[#4a6080]">
              Follow verified companies you want to prioritize ({watchlistIds.length} selected).
            </p>
          </div>
        </div>

        <div className="flex gap-2">
          <div className="search-input-group flex-1">
            <Search className="w-4 h-4 search-icon" aria-hidden="true" />
            <input
              id="company-watchlist-search"
              type="text"
              aria-label="Search verified companies"
              value={companyQuery}
              disabled={saving}
              onChange={(e) => setCompanyQuery(e.target.value)}
              onKeyDown={handleSearchKeyDown}
              placeholder="Search companies by name or domain..."
            />
          </div>
          <button
            type="button"
            disabled={loadingCompanies || saving}
            onClick={() => {
              void loadCompanies(companyQuery);
            }}
            className="btn-secondary shrink-0"
          >
            Search
          </button>
        </div>

        {loadingCompanies ? (
          <SkeletonCard variant="list" count={3} />
        ) : companiesError ? (
          <div
            role="alert"
            className="bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-[13px]"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-[#ba1a1a]" aria-hidden="true" />
              <span>{companiesError}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                void loadCompanies(companyQuery);
              }}
              className="btn-secondary text-[12px] py-1.5 px-3"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              Retry
            </button>
          </div>
        ) : companies.length === 0 ? (
          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 text-[13px] text-[#4a6080]">
            No verified companies match your search yet — you will still receive matches from job
            APIs and curated feeds.
          </div>
        ) : (
          <div className="max-h-64 overflow-y-auto space-y-2 pr-1">
            {companies.map((company) => {
              const following = watchlistIds.includes(company.id);
              return (
                <div
                  key={company.id}
                  className="bg-[#f8f9ff] border border-[#d4dde8] rounded-xl px-3.5 py-2.5 flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <Building2
                        className="w-3.5 h-3.5 text-[#136299] shrink-0"
                        aria-hidden="true"
                      />
                      <span className="text-[13px] font-bold text-[#0f1c2b] truncate">
                        {company.name}
                      </span>
                    </div>
                    <p className="text-[11.5px] text-[#4a6080] truncate">
                      {company.domain || company.ats_type || 'Verified career page'}
                      {company.last_job_count > 0 ? ` · ${company.last_job_count} open roles` : ''}
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={saving}
                    aria-pressed={following}
                    onClick={() => toggleWatchlist(company.id)}
                    className={`shrink-0 px-3 py-1.5 rounded-lg text-[12px] font-semibold border transition-colors cursor-pointer inline-flex items-center gap-1 ${
                      following
                        ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                        : 'bg-[#ffffff] border-[#d4dde8] text-[#0f1c2b] hover:border-[#5b9bd5]'
                    }`}
                  >
                    {following && <Check className="w-3.5 h-3.5" aria-hidden="true" />}
                    {following ? 'Following' : 'Follow'}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-[#e4efff]">
        <button
          type="button"
          disabled={saving}
          onClick={onBack}
          className="btn-secondary disabled:opacity-50"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          Back
        </button>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={saving}
            onClick={() => {
              void onSkip();
            }}
            className="btn-secondary disabled:opacity-50"
          >
            Skip with defaults
          </button>
          <button type="submit" disabled={saving} className="btn-primary disabled:opacity-50">
            {saving ? 'Saving...' : 'Save & Continue'}
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      </div>
    </form>
  );
}
