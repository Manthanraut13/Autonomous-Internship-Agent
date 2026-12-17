import { useState, type FormEvent } from 'react';
import { AlertCircle, ArrowLeft, ArrowRight } from 'lucide-react';
import type { Preferences } from '../../types/api';
import { TagInput } from './TagInput';
import { MAX_AGE_OPTIONS, dedupeStrings } from './wizardConstants';

export interface Step7FiltersProps {
  preferences: Preferences;
  saving: boolean;
  onSaveAndNext: (patch: {
    include_keywords: string[];
    exclude_keywords: string[];
    exclude_companies: string[];
    min_stipend: number | null;
    max_age_days: number;
    min_quick_score: number;
  }) => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

export function Step7Filters({
  preferences,
  saving,
  onSaveAndNext,
  onBack,
  onSkip,
}: Step7FiltersProps) {
  const [includeKeywords, setIncludeKeywords] = useState<string[]>(() =>
    dedupeStrings(preferences.include_keywords),
  );
  const [excludeKeywords, setExcludeKeywords] = useState<string[]>(() =>
    dedupeStrings(preferences.exclude_keywords),
  );
  const [excludeCompanies, setExcludeCompanies] = useState<string[]>(() =>
    dedupeStrings(preferences.exclude_companies),
  );
  const [minStipendText, setMinStipendText] = useState<string>(
    preferences.min_stipend !== null && preferences.min_stipend !== undefined
      ? String(preferences.min_stipend)
      : '',
  );
  const [maxAgeDays, setMaxAgeDays] = useState<number>(preferences.max_age_days || 7);
  const [minMatchScore, setMinMatchScore] = useState<number>(
    Number.isFinite(preferences.min_quick_score) ? preferences.min_quick_score : 40,
  );
  const [validationError, setValidationError] = useState<string | null>(null);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setValidationError(null);

    const trimmedStipend = minStipendText.trim();
    let parsedStipend: number | null = null;
    if (trimmedStipend !== '') {
      const num = Number(trimmedStipend);
      if (!Number.isFinite(num) || num < 0) {
        setValidationError('Minimum monthly stipend must be 0 or higher, or left blank.');
        return;
      }
      parsedStipend = Math.floor(num);
    }

    if (!Number.isFinite(maxAgeDays) || maxAgeDays < 1 || maxAgeDays > 365) {
      setValidationError('Maximum job age must be between 1 and 365 days.');
      return;
    }

    if (!Number.isFinite(minMatchScore) || minMatchScore < 0 || minMatchScore > 100) {
      setValidationError('Minimum match score must be between 0 and 100.');
      return;
    }

    void onSaveAndNext({
      include_keywords: dedupeStrings(includeKeywords),
      exclude_keywords: dedupeStrings(excludeKeywords),
      exclude_companies: dedupeStrings(excludeCompanies),
      min_stipend: parsedStipend,
      max_age_days: Math.floor(maxAgeDays),
      min_quick_score: Math.round(minMatchScore),
    });
  };

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Fine-tune your filters
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Set optional keywords, stipend minimums, and match thresholds. All defaults work great if
          you prefer to skip for now.
        </p>
      </header>

      {validationError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
          <span>{validationError}</span>
        </div>
      )}

      <TagInput
        id="include-keywords-input"
        label="Boost / preferred keywords"
        value={includeKeywords}
        onChange={setIncludeKeywords}
        placeholder="e.g. TypeScript, Summer 2026, Paid"
        helperText="Listings mentioning these keywords receive higher priority."
        disabled={saving}
      />

      <TagInput
        id="exclude-keywords-input"
        label="Words to exclude"
        value={excludeKeywords}
        onChange={setExcludeKeywords}
        placeholder="e.g. unpaid, senior, director"
        helperText="Skip listings whose title or description contains these words."
        disabled={saving}
      />

      <TagInput
        id="exclude-companies-input"
        label="Companies to skip"
        value={excludeCompanies}
        onChange={setExcludeCompanies}
        placeholder="e.g. Example Corp"
        helperText="Hide internships from specific companies you are not interested in."
        disabled={saving}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="space-y-1.5">
          <label htmlFor="min-stipend-input" className="block text-[13px] font-bold text-[#0f1c2b]">
            Minimum monthly stipend (optional)
          </label>
          <input
            id="min-stipend-input"
            type="number"
            min={0}
            step={100}
            disabled={saving}
            value={minStipendText}
            onChange={(e) => setMinStipendText(e.target.value)}
            placeholder="No minimum"
            className="w-full px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
          />
          <p className="text-[11.5px] text-[#4a6080]">
            Leave blank to include roles that do not list compensation publicly.
          </p>
        </div>

        <div className="space-y-1.5">
          <label htmlFor="max-age-select" className="block text-[13px] font-bold text-[#0f1c2b]">
            Maximum posting age
          </label>
          <select
            id="max-age-select"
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
          <p className="text-[11.5px] text-[#4a6080]">
            Older listings are automatically filtered out.
          </p>
        </div>
      </div>

      <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor="min-match-score" className="text-[13px] font-bold text-[#0f1c2b]">
            Minimum match score
          </label>
          <span className="font-mono text-[13px] font-bold text-[#136299]">
            {minMatchScore} / 100
          </span>
        </div>
        <input
          id="min-match-score"
          type="range"
          min={0}
          max={100}
          step={5}
          disabled={saving}
          value={minMatchScore}
          onChange={(e) => setMinMatchScore(Number(e.target.value))}
          className="w-full accent-[#136299] cursor-pointer"
        />
        <p className="text-[12px] text-[#4a6080]">
          Lower scores show more internships; higher scores focus only on closer matches. 40 is a
          balanced starting point.
        </p>
      </div>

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
