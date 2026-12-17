import { useCallback, useEffect, useId, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  HelpCircle,
  Mail,
  RefreshCw,
  Save,
  SlidersHorizontal,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import { ApiError, getPreferences, getSources, updatePreferences } from '../lib/api';
import type {
  DigestMode,
  Preferences,
  PreferencesUpdateRequest,
  RemoteMode,
  SourceItem,
} from '../types/api';
import { TagInput } from './onboarding/TagInput';
import {
  DIGEST_MODE_OPTIONS,
  FIELD_PRESETS,
  JOB_TYPE_PRESETS,
  LOCATION_PRESETS,
  MAX_AGE_OPTIONS,
  REMOTE_MODE_OPTIONS,
  SOURCE_KIND_LABELS,
  TARGET_ROLE_SUGGESTIONS,
  createDefaultPreferences,
  dedupeStrings,
} from './onboarding/wizardConstants';

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) {
    return err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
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

interface FieldTooltipProps {
  topic: string;
  explanation: string;
}

function FieldTooltip({ topic, explanation }: FieldTooltipProps) {
  const [open, setOpen] = useState(false);
  const panelId = useId();

  return (
    <div className="space-y-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`What does ${topic} do?`}
        title={explanation}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#f4f7fb] border border-[#d4dde8] text-[11px] font-semibold text-[#136299] hover:bg-[#e4efff] transition-colors cursor-pointer"
      >
        <HelpCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        <span>What does this do?</span>
      </button>

      {open && (
        <div
          id={panelId}
          role="note"
          className="bg-[#eef4ff] border border-[#c5d7ee] rounded-lg px-3 py-2 text-[12px] text-[#0f1c2b] leading-relaxed"
        >
          {explanation}
        </div>
      )}
    </div>
  );
}

export function PreferencesPage() {
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  const [prefsMeta, setPrefsMeta] = useState<Preferences>(() => createDefaultPreferences());
  const [jobTypes, setJobTypes] = useState<string[]>([]);
  const [targetRoles, setTargetRoles] = useState<string[]>([]);
  const [fields, setFields] = useState<string[]>([]);
  const [remoteMode, setRemoteMode] = useState<RemoteMode>('any');
  const [locations, setLocations] = useState<string[]>([]);
  const [includeKeywords, setIncludeKeywords] = useState<string[]>([]);
  const [excludeKeywords, setExcludeKeywords] = useState<string[]>([]);
  const [excludeCompanies, setExcludeCompanies] = useState<string[]>([]);
  const [minStipendText, setMinStipendText] = useState('');
  const [maxAgeDays, setMaxAgeDays] = useState<number>(7);
  const [minQuickScore, setMinQuickScore] = useState<number>(40);
  const [digestMode, setDigestMode] = useState<DigestMode>('both');

  const [sources, setSources] = useState<SourceItem[]>([]);
  const [sourcesLoaded, setSourcesLoaded] = useState(false);
  const [loadingSources, setLoadingSources] = useState(false);
  const [sourcesError, setSourcesError] = useState<string | null>(null);
  const [enabledSources, setEnabledSources] = useState<string[]>([]);

  const applyPreferencesState = useCallback((prefs: Preferences) => {
    setPrefsMeta(prefs);
    setJobTypes(dedupeStrings(prefs.job_types));
    setTargetRoles(dedupeStrings(prefs.target_roles));
    setFields(dedupeStrings(prefs.fields));
    setRemoteMode(prefs.remote_mode || 'any');
    setLocations(dedupeStrings(prefs.locations));
    setIncludeKeywords(dedupeStrings(prefs.include_keywords));
    setExcludeKeywords(dedupeStrings(prefs.exclude_keywords));
    setExcludeCompanies(dedupeStrings(prefs.exclude_companies));
    setMinStipendText(
      prefs.min_stipend !== null && prefs.min_stipend !== undefined
        ? String(prefs.min_stipend)
        : '',
    );
    setMaxAgeDays(prefs.max_age_days || 7);
    setMinQuickScore(Number.isFinite(prefs.min_quick_score) ? prefs.min_quick_score : 40);
    setDigestMode(prefs.digest_mode || 'both');
    setEnabledSources(dedupeStrings(prefs.enabled_sources));
  }, []);

  const retrySources = useCallback(async () => {
    setLoadingSources(true);
    setSourcesError(null);
    try {
      const res = await getSources();
      setSources(res.sources);
      setSourcesLoaded(true);
      setEnabledSources((prev) =>
        prev.length > 0 ? prev : dedupeStrings(res.enabled_sources),
      );
    } catch (err) {
      setSourcesLoaded(false);
      setSourcesError(
        extractErrorMessage(err, 'Could not load job sources right now. Your saved sources remain unchanged.'),
      );
    } finally {
      setLoadingSources(false);
    }
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    setSourcesError(null);

    const [prefsResult, sourcesResult] = await Promise.allSettled([
      getPreferences(),
      getSources(),
    ]);

    if (prefsResult.status === 'rejected') {
      setLoadError(
        extractErrorMessage(prefsResult.reason, 'Could not load your preferences right now.'),
      );
      setLoading(false);
      return;
    }

    const prefs = prefsResult.value;
    applyPreferencesState(prefs);

    if (sourcesResult.status === 'fulfilled') {
      setSources(sourcesResult.value.sources);
      setSourcesLoaded(true);
      if (prefs.enabled_sources.length === 0 && sourcesResult.value.enabled_sources.length > 0) {
        setEnabledSources(dedupeStrings(sourcesResult.value.enabled_sources));
      }
    } else {
      setSources([]);
      setSourcesLoaded(false);
      setSourcesError(
        extractErrorMessage(
          sourcesResult.reason,
          'Could not load job sources right now. Saving other preferences will keep your existing source selections intact.',
        ),
      );
    }

    setLoading(false);
  }, [applyPreferencesState]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const toggleJobType = (value: string) => {
    setJobTypes((prev) => {
      const lower = value.toLowerCase();
      return prev.some((item) => item.toLowerCase() === lower)
        ? prev.filter((item) => item.toLowerCase() !== lower)
        : [...prev, value];
    });
  };

  const toggleSource = (key: string) => {
    setEnabledSources((prev) =>
      prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key],
    );
  };

  const selectHealthySources = () => {
    setEnabledSources(
      sources
        .filter((src) => src.globally_enabled && src.status !== 'down')
        .map((src) => src.key),
    );
  };

  const clearSources = () => {
    setEnabledSources([]);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaveError(null);
    setSaveSuccess(null);

    const trimmedStipend = minStipendText.trim();
    let parsedStipend: number | null = null;
    if (trimmedStipend !== '') {
      const num = Number(trimmedStipend);
      if (!Number.isFinite(num) || num < 0) {
        setSaveError('Minimum monthly stipend must be 0 or higher, or left blank.');
        return;
      }
      parsedStipend = Math.floor(num);
    }

    if (!Number.isFinite(maxAgeDays) || maxAgeDays < 1 || maxAgeDays > 365) {
      setSaveError('Maximum posting age must be between 1 and 365 days.');
      return;
    }

    if (!Number.isFinite(minQuickScore) || minQuickScore < 0 || minQuickScore > 100) {
      setSaveError('Minimum match score must be between 0 and 100.');
      return;
    }

    const payload: PreferencesUpdateRequest = {
      job_types: dedupeStrings(jobTypes),
      target_roles: dedupeStrings(targetRoles),
      fields: dedupeStrings(fields),
      remote_mode: remoteMode,
      locations: dedupeStrings(locations),
      include_keywords: dedupeStrings(includeKeywords),
      exclude_keywords: dedupeStrings(excludeKeywords),
      exclude_companies: dedupeStrings(excludeCompanies),
      min_stipend: parsedStipend,
      max_age_days: Math.floor(maxAgeDays),
      min_quick_score: Math.round(minQuickScore),
      digest_mode: digestMode,
    };

    if (sourcesLoaded) {
      payload.enabled_sources = dedupeStrings(enabledSources);
    }

    setSaving(true);
    try {
      const updated = await updatePreferences(payload);
      applyPreferencesState(updated);
      setSaveSuccess('Preferences saved. Your next scheduled scan will use these settings.');
    } catch (err) {
      setSaveError(extractErrorMessage(err, 'Could not save preferences right now.'));
    } finally {
      setSaving(false);
    }
  };

  const availableJobTypes = dedupeStrings([...JOB_TYPE_PRESETS, ...jobTypes]);

  if (loading) {
    return (
      <div
        className="max-w-4xl mx-auto space-y-5"
        aria-busy="true"
        aria-label="Loading preferences"
      >
        <p className="text-[13px] text-[#4a6080]">Loading your matching preferences...</p>
        <SkeletonCard variant="panel" count={3} />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="max-w-3xl mx-auto py-4">
        <div
          role="alert"
          className="bg-[#ffffff] border border-[#ba1a1a]/30 rounded-2xl p-6 shadow-sm space-y-4"
        >
          <div className="flex items-start gap-3 text-[#93000a]">
            <AlertCircle className="w-5 h-5 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <div className="space-y-1">
              <h1 className="text-[18px] font-bold text-[#0f1c2b]">Unable to load preferences</h1>
              <p className="text-[13px] text-[#4a6080]">{loadError}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              void loadAll();
            }}
            className="btn-primary"
          >
            <RefreshCw className="w-4 h-4" aria-hidden="true" />
            Try again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#e4efff] text-[#136299] text-[11.5px] font-bold">
            <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Search &amp; Matching Preferences</span>
          </div>
          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">Preferences</h1>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">
            Adjust what roles, locations, sources, filters, and email digests your agent uses.
            Changes apply automatically to your next scheduled scan.
          </p>
        </div>
      </header>

      {saveError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
          <span>{saveError}</span>
        </div>
      )}

      {saveSuccess && (
        <div
          role="status"
          className="flex items-start gap-2.5 bg-[#8df5df]/35 border border-[#006b5c]/30 text-[#005045] rounded-xl p-3.5 text-[13px] font-medium"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-[#006b5c]" aria-hidden="true" />
          <span>{saveSuccess}</span>
        </div>
      )}

      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-6">
        <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-5">
          <div className="space-y-1">
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">1. Roles &amp; Interests</h2>
            <p className="text-[12.5px] text-[#4a6080]">
              Tell the agent which kinds of opportunities and job titles to prioritize.
            </p>
          </div>

          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[13px] font-bold text-[#0f1c2b]">Opportunity types</span>
            </div>
            <FieldTooltip
              topic="opportunity types"
              explanation="Controls which employment types are kept during each scan (for example Internship, Co-op, or Full-time). Leave all unselected to accept any type."
            />
            <div className="flex flex-wrap gap-2" role="group" aria-label="Opportunity types">
              {availableJobTypes.map((typeOption) => {
                const selected = jobTypes.some(
                  (item) => item.toLowerCase() === typeOption.toLowerCase(),
                );
                return (
                  <button
                    key={typeOption}
                    type="button"
                    disabled={saving}
                    aria-pressed={selected}
                    onClick={() => toggleJobType(typeOption)}
                    className={`px-3.5 py-2 rounded-xl text-[13px] font-semibold border transition-colors cursor-pointer ${
                      selected
                        ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                        : 'bg-[#f8f9ff] border-[#d4dde8] text-[#0f1c2b] hover:border-[#5b9bd5]'
                    }`}
                  >
                    {selected ? `✓ ${typeOption}` : typeOption}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-[#e4efff]">
            <FieldTooltip
              topic="target roles"
              explanation="Titles you are aiming for (like Software Engineer Intern or Product Management Intern). Jobs matching these titles score much higher in your inbox."
            />
            <TagInput
              id="prefs-target-roles"
              label="Target roles"
              value={targetRoles}
              onChange={setTargetRoles}
              suggestions={TARGET_ROLE_SUGGESTIONS}
              maxItems={30}
              disabled={saving}
              placeholder="e.g. Software Engineer Intern, Product Analyst Intern"
              helperText="Add job titles you want the agent to look for."
              addButtonLabel="Add role"
            />
          </div>

          <div className="space-y-2 pt-2 border-t border-[#e4efff]">
            <FieldTooltip
              topic="fields and domains"
              explanation="Broader subject areas (such as AI & Data Science or Finance & Consulting) that help match relevant roles even when a company uses an unusual job title."
            />
            <TagInput
              id="prefs-fields"
              label="Fields & domains"
              value={fields}
              onChange={setFields}
              suggestions={FIELD_PRESETS}
              maxItems={20}
              disabled={saving}
              placeholder="e.g. Software & Engineering, AI & Data Science"
              helperText="Pick or add the industries and disciplines you want to explore."
              addButtonLabel="Add field"
            />
          </div>
        </section>

        <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-5">
          <div className="space-y-1">
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">2. Work Mode &amp; Locations</h2>
            <p className="text-[12.5px] text-[#4a6080]">
              Choose whether you want remote, hybrid, or on-site roles and which cities or regions
              to include.
            </p>
          </div>

          <fieldset className="space-y-2.5">
            <legend className="text-[13px] font-bold text-[#0f1c2b]">Work mode</legend>
            <FieldTooltip
              topic="work mode"
              explanation="Filters listings by where you work. 'Any work mode' keeps remote, hybrid, and on-site roles; 'Remote only' filters out office-only roles."
            />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {REMOTE_MODE_OPTIONS.map((option) => {
                const checked = remoteMode === option.value;
                return (
                  <label
                    key={option.value}
                    className={`flex items-start gap-2.5 p-3.5 rounded-xl border cursor-pointer transition-colors ${
                      checked
                        ? 'bg-[#eef4ff] border-[#136299]'
                        : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                    }`}
                  >
                    <input
                      type="radio"
                      name="remote_mode"
                      value={option.value}
                      checked={checked}
                      disabled={saving}
                      onChange={() => setRemoteMode(option.value)}
                      className="mt-0.5 accent-[#136299]"
                    />
                    <span className="space-y-0.5">
                      <span className="block text-[13px] font-bold text-[#0f1c2b]">
                        {option.label}
                      </span>
                      <span className="block text-[12px] text-[#4a6080]">{option.description}</span>
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          <div className="space-y-2 pt-2 border-t border-[#e4efff]">
            <FieldTooltip
              topic="preferred locations"
              explanation="Cities, countries, or 'Remote'. Roles in these locations match cleanly; if you leave this blank, all locations are allowed."
            />
            <TagInput
              id="prefs-locations"
              label="Preferred locations"
              value={locations}
              onChange={setLocations}
              suggestions={LOCATION_PRESETS}
              maxItems={30}
              disabled={saving}
              placeholder="e.g. Bengaluru, Remote, London"
              helperText="Add cities, countries, or Remote."
              addButtonLabel="Add location"
            />
          </div>
        </section>

        <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1">
              <h2 className="text-[16px] font-bold text-[#0f1c2b]">3. Job Sources</h2>
              <p className="text-[12.5px] text-[#4a6080]">
                Choose which career-page connectors and job APIs your agent scans for you.
              </p>
            </div>
            {sourcesLoaded && sources.length > 0 && (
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

          <FieldTooltip
            topic="job sources"
            explanation="Each source scans a group of verified company career boards or official job feeds. Unchecking a slow or irrelevant source narrows future scans to your preferred boards."
          />

          {loadingSources ? (
            <SkeletonCard variant="list" count={2} />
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
                  void retrySources();
                }}
                className="btn-secondary text-[12px] py-1.5 px-3"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                Retry sources
              </button>
            </div>
          ) : sources.length === 0 ? (
            <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 text-[13px] text-[#4a6080]">
              No job sources are configured yet.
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

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3 text-[12.5px] text-[#41474f]">
            <span>
              Company watchlist &amp; muted companies ({prefsMeta.watchlist_company_ids.length}{' '}
              followed, {prefsMeta.muted_company_ids.length} muted) are preserved automatically.
            </span>
            <Link
              to="/sources"
              className="inline-flex items-center gap-1 font-semibold text-[#136299] hover:underline"
            >
              <span>Manage company watchlist</span>
              <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </div>
        </section>

        <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-5">
          <div className="space-y-1">
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">4. Keywords &amp; Filters</h2>
            <p className="text-[12.5px] text-[#4a6080]">
              Boost specific skills or terms, filter out unwanted listings, and set score &amp;
              freshness thresholds.
            </p>
          </div>

          <div className="space-y-2">
            <FieldTooltip
              topic="boost keywords"
              explanation="Listings mentioning any of these words in their title or description receive a priority boost in your match score."
            />
            <TagInput
              id="prefs-include-keywords"
              label="Boost / preferred keywords"
              value={includeKeywords}
              onChange={setIncludeKeywords}
              disabled={saving}
              placeholder="e.g. TypeScript, Summer 2026, Paid"
              helperText="Optional words that raise a job's ranking when present."
            />
          </div>

          <div className="space-y-2 pt-2 border-t border-[#e4efff]">
            <FieldTooltip
              topic="excluded words"
              explanation="Any job whose title or description contains one of these words is automatically skipped before appearing in your inbox."
            />
            <TagInput
              id="prefs-exclude-keywords"
              label="Words to exclude"
              value={excludeKeywords}
              onChange={setExcludeKeywords}
              disabled={saving}
              placeholder="e.g. unpaid, senior, director"
              helperText="Hide roles containing these words."
            />
          </div>

          <div className="space-y-2 pt-2 border-t border-[#e4efff]">
            <FieldTooltip
              topic="excluded companies"
              explanation="Company names listed here will never appear in your Matches inbox or digest emails."
            />
            <TagInput
              id="prefs-exclude-companies"
              label="Companies to exclude"
              value={excludeCompanies}
              onChange={setExcludeCompanies}
              disabled={saving}
              placeholder="e.g. Example Corp"
              helperText="Skip listings from specific company names."
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-[#e4efff]">
            <div className="space-y-2">
              <label
                htmlFor="prefs-min-stipend"
                className="block text-[13px] font-bold text-[#0f1c2b]"
              >
                Minimum monthly stipend (optional)
              </label>
              <FieldTooltip
                topic="minimum monthly stipend"
                explanation="Filters out jobs that advertise a lower monthly pay. Roles that do not list compensation publicly are still included unless you add 'unpaid' to excluded words."
              />
              <input
                id="prefs-min-stipend"
                type="number"
                min={0}
                step={100}
                disabled={saving}
                value={minStipendText}
                onChange={(e) => setMinStipendText(e.target.value)}
                placeholder="No minimum"
                className="w-full px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
              />
            </div>

            <div className="space-y-2">
              <label htmlFor="prefs-max-age" className="block text-[13px] font-bold text-[#0f1c2b]">
                Maximum posting age
              </label>
              <FieldTooltip
                topic="maximum posting age"
                explanation="Skips stale postings older than this many days so you focus on active openings where applications are still reviewed."
              />
              <select
                id="prefs-max-age"
                disabled={saving}
                value={maxAgeDays}
                onChange={(e) => setMaxAgeDays(Number(e.target.value))}
                className="select-filter w-full"
              >
                {MAX_AGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
                {!MAX_AGE_OPTIONS.some((opt) => opt.value === maxAgeDays) && (
                  <option value={maxAgeDays}>Last {maxAgeDays} days</option>
                )}
              </select>
            </div>
          </div>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="prefs-min-score" className="text-[13px] font-bold text-[#0f1c2b]">
                Minimum match score
              </label>
              <span className="font-mono text-[13px] font-bold text-[#136299]">
                {minQuickScore} / 100
              </span>
            </div>
            <FieldTooltip
              topic="minimum match score"
              explanation="Each listing gets a 0–100 quick score based on your profile skills, target roles, and keywords. Raising this score keeps only closer matches; lowering it shows more opportunities."
            />
            <input
              id="prefs-min-score"
              type="range"
              min={0}
              max={100}
              step={5}
              disabled={saving}
              value={minQuickScore}
              onChange={(e) => setMinQuickScore(Number(e.target.value))}
              className="w-full accent-[#136299] cursor-pointer"
            />
          </div>
        </section>

        <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <Mail className="w-4 h-4 text-[#136299]" aria-hidden="true" />
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">5. Email Digest Schedule</h2>
          </div>
          <FieldTooltip
            topic="email digest schedule"
            explanation="Controls when summary emails are sent after the 9:00 AM and 9:00 PM IST runs. Your in-app Matches inbox always updates after every scan regardless of email preference."
          />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {DIGEST_MODE_OPTIONS.map((opt) => {
              const checked = digestMode === opt.value;
              return (
                <label
                  key={opt.value}
                  className={`flex items-start gap-2.5 p-3.5 rounded-xl border cursor-pointer transition-colors ${
                    checked
                      ? 'bg-[#eef4ff] border-[#136299]'
                      : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                  }`}
                >
                  <input
                    type="radio"
                    name="digest_mode"
                    value={opt.value}
                    checked={checked}
                    disabled={saving}
                    onChange={() => setDigestMode(opt.value)}
                    className="mt-0.5 accent-[#136299]"
                  />
                  <span className="space-y-0.5">
                    <span className="block text-[13px] font-bold text-[#0f1c2b]">{opt.label}</span>
                    <span className="block text-[12px] text-[#4a6080]">{opt.detail}</span>
                  </span>
                </label>
              );
            })}
          </div>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <p className="text-[12px] text-[#4a6080]">
            {prefsMeta.updated_at
              ? `Last updated: ${new Date(prefsMeta.updated_at).toLocaleString()}`
              : 'Using default preferences until saved'}
          </p>
          <button type="submit" disabled={saving} className="btn-primary disabled:opacity-50">
            <Save className="w-4 h-4" aria-hidden="true" />
            {saving ? 'Saving preferences...' : 'Save preferences'}
          </button>
        </div>
      </form>
    </div>
  );
}
