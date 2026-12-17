import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  ExternalLink,
  EyeOff,
  Plus,
  RefreshCw,
  Search,
  Star,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import {
  ApiError,
  getCompanies,
  getSources,
  suggestCompany,
  updateEnabledSources,
  updateWatchlist,
} from '../lib/api';
import type { CompanyItem, SourceItem } from '../types/api';

const SOURCE_BADGE: Record<string, { label: string; cls: string }> = {
  healthy: { label: 'Healthy', cls: 'bg-[#e6f7f4] text-[#006b5c] border-[#b7e4dc]' },
  degraded: { label: 'Degraded', cls: 'bg-[#fff3e0] text-[#9a5b13] border-[#f3d1a5]' },
  down: { label: 'Temporarily unavailable', cls: 'bg-[#ffdad6]/70 text-[#93000a] border-[#ba1a1a]/30' },
};

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function SourcesPage() {
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [enabledSources, setEnabledSources] = useState<string[]>([]);
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [totalCompanies, setTotalCompanies] = useState(0);
  const [watchlistIds, setWatchlistIds] = useState<string[]>([]);
  const [mutedIds, setMutedIds] = useState<string[]>([]);

  const [searchQuery, setSearchQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [savingSources, setSavingSources] = useState(false);
  const [savingWatchlist, setSavingWatchlist] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [suggestInput, setSuggestInput] = useState('');
  const [suggesting, setSuggesting] = useState(false);
  const [suggestResult, setSuggestResult] = useState<string | null>(null);

  const loadAll = useCallback(async (q?: string) => {
    setLoading(true);
    setError(null);
    try {
      const [srcRes, compRes] = await Promise.all([
        getSources(),
        getCompanies({ q: q?.trim() || undefined, limit: 50 }),
      ]);
      setSources(srcRes.sources);
      setEnabledSources(srcRes.enabled_sources);
      setCompanies(compRes.items);
      setTotalCompanies(compRes.total);
      setWatchlistIds(compRes.watchlist_company_ids);
      setMutedIds(compRes.muted_company_ids);
    } catch (err) {
      setError(getErrorMessage(err, 'Could not load sources and companies.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleToggleSource = async (key: string) => {
    if (savingSources) return;
    const prev = enabledSources;
    const next = prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key];
    setEnabledSources(next);
    setSavingSources(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await updateEnabledSources(next);
      setEnabledSources(res.enabled_sources);
      setFeedback('Source preferences saved.');
    } catch (err) {
      setEnabledSources(prev);
      setError(getErrorMessage(err, 'Failed to update source selection.'));
    } finally {
      setSavingSources(false);
    }
  };

  const handleToggleWatchlist = async (companyId: string, mode: 'watch' | 'mute') => {
    if (savingWatchlist) return;
    const prevWatch = watchlistIds;
    const prevMute = mutedIds;

    let nextWatch = prevWatch;
    let nextMute = prevMute;
    if (mode === 'watch') {
      nextWatch = prevWatch.includes(companyId)
        ? prevWatch.filter((id) => id !== companyId)
        : [...prevWatch, companyId];
      nextMute = prevMute.filter((id) => id !== companyId);
    } else {
      nextMute = prevMute.includes(companyId)
        ? prevMute.filter((id) => id !== companyId)
        : [...prevMute, companyId];
      nextWatch = prevWatch.filter((id) => id !== companyId);
    }

    setWatchlistIds(nextWatch);
    setMutedIds(nextMute);
    setSavingWatchlist(true);
    setError(null);
    try {
      const res = await updateWatchlist({
        watchlist_company_ids: nextWatch,
        muted_company_ids: nextMute,
      });
      setWatchlistIds(res.watchlist_company_ids);
      setMutedIds(res.muted_company_ids);
    } catch (err) {
      setWatchlistIds(prevWatch);
      setMutedIds(prevMute);
      setError(getErrorMessage(err, 'Failed to update company list.'));
    } finally {
      setSavingWatchlist(false);
    }
  };

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    void loadAll(searchQuery);
  };

  const handleSuggestSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const val = suggestInput.trim();
    if (!val || suggesting) return;
    setSuggesting(true);
    setSuggestResult(null);
    setError(null);
    try {
      const res = await suggestCompany(val);
      setSuggestResult(res.reason || `Submitted (${res.status}).`);
      setSuggestInput('');
      if (res.status === 'approved' && res.company) {
        setCompanies((prev) => [res.company!, ...prev]);
        setTotalCompanies((c) => c + 1);
      }
    } catch (err) {
      setError(getErrorMessage(err, 'Could not submit company suggestion.'));
    } finally {
      setSuggesting(false);
    }
  };

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Sources &amp; Companies
        </h1>
        <p className="text-[13px] text-[#4a6080]">
          Choose which public company career APIs and job feeds we check for you, follow target
          companies, or suggest new ones.
        </p>
      </header>

      {error && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => void loadAll(searchQuery)}
            className="text-[12px] font-semibold underline shrink-0 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {feedback && (
        <div
          role="status"
          className="flex items-center gap-2 bg-[#e6f7f4] border border-[#b7e4dc] text-[#006b5c] rounded-xl p-3 text-[13px]"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{feedback}</span>
        </div>
      )}

      {loading ? (
        <SkeletonCard variant="panel" count={2} />
      ) : (
        <>
          <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[16px] font-bold text-[#0f1c2b]">Job Sources</h2>
              <button
                type="button"
                onClick={() => void loadAll(searchQuery)}
                className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                Refresh health
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {sources.map((src) => {
                const enabled = enabledSources.includes(src.key);
                const badge = SOURCE_BADGE[src.status] ?? SOURCE_BADGE.healthy;
                return (
                  <label
                    key={src.key}
                    className={`flex items-start justify-between gap-3 p-3.5 rounded-xl border cursor-pointer transition-colors ${
                      enabled
                        ? 'bg-[#eef4ff] border-[#136299]'
                        : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                    }`}
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      <input
                        type="checkbox"
                        checked={enabled}
                        disabled={savingSources || !src.globally_enabled}
                        onChange={() => void handleToggleSource(src.key)}
                        className="mt-1 rounded border-[#d4dde8] text-[#136299]"
                      />
                      <div className="min-w-0">
                        <div className="text-[13.5px] font-bold text-[#0f1c2b] truncate">
                          {src.display_name}
                        </div>
                        <div className="text-[11.5px] text-[#4a6080]">
                          {src.company_count > 0
                            ? `${src.company_count} companies tracked`
                            : src.kind.replace('_', ' ')}
                        </div>
                      </div>
                    </div>
                    <span
                      className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border shrink-0 ${badge.cls}`}
                    >
                      {badge.label}
                    </span>
                  </label>
                );
              })}
            </div>
          </section>

          <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-4">
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">Suggest a Company</h2>
            <p className="text-[12.5px] text-[#4a6080]">
              Enter a company name or careers page URL (up to 5 per day). Verified ATS or
              structured career pages are added automatically.
            </p>
            <form onSubmit={handleSuggestSubmit} className="flex flex-col sm:flex-row gap-2.5">
              <input
                type="text"
                value={suggestInput}
                onChange={(e) => setSuggestInput(e.target.value)}
                placeholder="e.g. https://stripe.com/jobs or Linear"
                aria-label="Company name or careers URL"
                className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
              />
              <button
                type="submit"
                disabled={suggesting || !suggestInput.trim()}
                className="btn-primary inline-flex items-center justify-center gap-1.5"
              >
                <Plus className="w-4 h-4" aria-hidden="true" />
                {suggesting ? 'Checking...' : 'Suggest company'}
              </button>
            </form>
            {suggestResult && (
              <p role="status" className="text-[12.5px] text-[#006b5c] font-medium">
                {suggestResult}
              </p>
            )}
          </section>

          <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                <h2 className="text-[16px] font-bold text-[#0f1c2b]">
                  Company Directory ({totalCompanies})
                </h2>
              </div>
              <form onSubmit={handleSearchSubmit} className="flex items-center gap-2">
                <div className="relative">
                  <Search
                    className="w-3.5 h-3.5 text-[#7a95b0] absolute left-2.5 top-1/2 -translate-y-1/2"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search companies..."
                    aria-label="Search companies"
                    className="pl-8 pr-3 py-1.5 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[12.5px] text-[#0f1c2b] focus:outline-none focus:border-[#136299]"
                  />
                </div>
                <button type="submit" className="btn-secondary text-[12px] py-1.5 px-3">
                  Search
                </button>
              </form>
            </div>

            {companies.length === 0 ? (
              <p className="text-[13px] text-[#4a6080] py-4 text-center">
                No companies matched your search. Try suggesting one above.
              </p>
            ) : (
              <ul className="divide-y divide-[#eef2f7]">
                {companies.map((comp) => {
                  const watched = watchlistIds.includes(comp.id);
                  const muted = mutedIds.includes(comp.id);
                  return (
                    <li
                      key={comp.id}
                      className="py-3 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-[13.5px] font-bold text-[#0f1c2b]">
                            {comp.name}
                          </span>
                          {comp.ats_type && (
                            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#eef2f7] text-[#4a6080]">
                              {comp.ats_type}
                            </span>
                          )}
                          {comp.status === 'unsupported' && comp.careers_url && (
                            <a
                              href={comp.careers_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-[11.5px] font-semibold text-[#136299] hover:underline"
                            >
                              Visit careers page
                              <ExternalLink className="w-3 h-3" aria-hidden="true" />
                            </a>
                          )}
                        </div>
                        {comp.domain && (
                          <div className="text-[11.5px] text-[#4a6080]">{comp.domain}</div>
                        )}
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          aria-pressed={watched}
                          disabled={savingWatchlist}
                          onClick={() => void handleToggleWatchlist(comp.id, 'watch')}
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[12px] font-semibold border cursor-pointer ${
                            watched
                              ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                              : 'bg-[#f8f9ff] border-[#d4dde8] text-[#0f1c2b] hover:border-[#136299]'
                          }`}
                        >
                          <Star className="w-3.5 h-3.5" aria-hidden="true" />
                          {watched ? 'Following' : 'Follow'}
                        </button>
                        <button
                          type="button"
                          aria-pressed={muted}
                          disabled={savingWatchlist}
                          onClick={() => void handleToggleWatchlist(comp.id, 'mute')}
                          className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[12px] font-semibold border cursor-pointer ${
                            muted
                              ? 'bg-[#984623] border-[#984623] text-[#ffffff]'
                              : 'bg-[#f8f9ff] border-[#d4dde8] text-[#4a6080] hover:border-[#984623]'
                          }`}
                        >
                          <EyeOff className="w-3.5 h-3.5" aria-hidden="true" />
                          {muted ? 'Muted' : 'Mute'}
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
