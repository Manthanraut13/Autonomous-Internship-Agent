import { useState, type FormEvent } from 'react';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import type { Preferences, RemoteMode } from '../../types/api';
import { TagInput } from './TagInput';
import {
  LOCATION_PRESETS,
  REMOTE_MODE_OPTIONS,
  dedupeStrings,
} from './wizardConstants';

export interface Step5LocationsProps {
  preferences: Preferences;
  saving: boolean;
  onSaveAndNext: (patch: {
    remote_mode: RemoteMode;
    locations: string[];
  }) => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

export function Step5Locations({
  preferences,
  saving,
  onSaveAndNext,
  onBack,
  onSkip,
}: Step5LocationsProps) {
  const [remoteMode, setRemoteMode] = useState<RemoteMode>(preferences.remote_mode || 'any');
  const [locations, setLocations] = useState<string[]>(() =>
    dedupeStrings(preferences.locations),
  );

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void onSaveAndNext({
      remote_mode: remoteMode,
      locations: dedupeStrings(locations),
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Where would you like to work?
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Choose your preferred work mode and target cities or countries. Leave locations blank if
          you are open to opportunities anywhere.
        </p>
      </header>

      <fieldset className="space-y-2.5">
        <legend className="text-[13px] font-bold text-[#0f1c2b]">Work mode</legend>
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
                  <span className="block text-[11.5px] text-[#4a6080]">{option.description}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <TagInput
        id="locations-input"
        label="Preferred locations"
        value={locations}
        onChange={setLocations}
        placeholder="e.g. Bengaluru, San Francisco, Remote"
        helperText="Leave empty if you are open to any location."
        suggestions={LOCATION_PRESETS}
        maxItems={30}
        disabled={saving}
        addButtonLabel="Add location"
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
