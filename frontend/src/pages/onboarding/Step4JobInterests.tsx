import { useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import type { Preferences } from '../../types/api';
import { TagInput } from './TagInput';
import {
  FIELD_PRESETS,
  JOB_TYPE_PRESETS,
  TARGET_ROLE_SUGGESTIONS,
  dedupeStrings,
} from './wizardConstants';

export interface Step4JobInterestsProps {
  preferences: Preferences;
  saving: boolean;
  onSaveAndNext: (patch: {
    job_types: string[];
    target_roles: string[];
    fields: string[];
  }) => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

export function Step4JobInterests({
  preferences,
  saving,
  onSaveAndNext,
  onBack,
  onSkip,
}: Step4JobInterestsProps) {
  const [jobTypes, setJobTypes] = useState<string[]>(() =>
    dedupeStrings(preferences.job_types),
  );
  const [targetRoles, setTargetRoles] = useState<string[]>(() =>
    dedupeStrings(preferences.target_roles),
  );
  const [fields, setFields] = useState<string[]>(() => dedupeStrings(preferences.fields));

  const toggleJobType = (preset: string) => {
    const exists = jobTypes.some((item) => item.toLowerCase() === preset.toLowerCase());
    if (exists) {
      setJobTypes((prev) => prev.filter((item) => item.toLowerCase() !== preset.toLowerCase()));
    } else {
      setJobTypes((prev) => dedupeStrings([...prev, preset]));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void onSaveAndNext({
      job_types: dedupeStrings(jobTypes),
      target_roles: dedupeStrings(targetRoles),
      fields: dedupeStrings(fields),
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          What roles are you looking for?
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Pick all that apply — you can update your target roles and fields anytime in Preferences.
        </p>
      </header>

      <fieldset className="space-y-2">
        <legend className="text-[13px] font-bold text-[#0f1c2b]">Opportunity types</legend>
        <p className="text-[12px] text-[#4a6080]">
          Select the kinds of positions you want included in your matches.
        </p>
        <div className="flex flex-wrap gap-2 pt-1">
          {JOB_TYPE_PRESETS.map((preset) => {
            const active = jobTypes.some((item) => item.toLowerCase() === preset.toLowerCase());
            return (
              <button
                key={preset}
                type="button"
                disabled={saving}
                aria-pressed={active}
                onClick={() => toggleJobType(preset)}
                className={`px-3.5 py-2 rounded-lg text-[13px] font-semibold border transition-colors cursor-pointer ${
                  active
                    ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                    : 'bg-[#f8f9ff] border-[#d4dde8] text-[#0f1c2b] hover:border-[#5b9bd5]'
                }`}
              >
                {active ? `✓ ${preset}` : preset}
              </button>
            );
          })}
        </div>
      </fieldset>

      <TagInput
        id="target-roles-input"
        label="Target roles"
        value={targetRoles}
        onChange={setTargetRoles}
        placeholder="e.g. Software Engineer Intern, Data Analyst"
        helperText="Add specific job titles you want to focus on, or pick from common suggestions."
        suggestions={TARGET_ROLE_SUGGESTIONS}
        maxItems={30}
        disabled={saving}
        addButtonLabel="Add role"
      />

      <TagInput
        id="fields-input"
        label="Fields & domains"
        value={fields}
        onChange={setFields}
        placeholder="e.g. AI & Data Science, Product & Design"
        helperText="Choose broad areas so you do not miss differently titled roles."
        suggestions={FIELD_PRESETS}
        maxItems={20}
        disabled={saving}
        addButtonLabel="Add field"
      />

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
