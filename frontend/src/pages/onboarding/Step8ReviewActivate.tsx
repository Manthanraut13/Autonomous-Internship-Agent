import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Mail,
  Pencil,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type { DigestMode, Preferences, Profile } from '../../types/api';
import {
  DIGEST_MODE_OPTIONS,
  EXPERIENCE_LEVEL_OPTIONS,
  REMOTE_MODE_OPTIONS,
  type WizardStepNumber,
} from './wizardConstants';

export interface Step8ReviewActivateProps {
  profile: Profile;
  preferences: Preferences;
  saving: boolean;
  onActivate: (digestMode: DigestMode) => Promise<void>;
  onBack: () => void;
  onJumpToStep: (step: WizardStepNumber) => void;
}

export function Step8ReviewActivate({
  profile,
  preferences,
  saving,
  onActivate,
  onBack,
  onJumpToStep,
}: Step8ReviewActivateProps) {
  const [digestMode, setDigestMode] = useState<DigestMode>(preferences.digest_mode || 'both');
  const [acceptPrivacy, setAcceptPrivacy] = useState(false);
  const [consentError, setConsentError] = useState<string | null>(null);

  const experienceLabel =
    EXPERIENCE_LEVEL_OPTIONS.find((item) => item.value === profile.experience_level)?.label ??
    profile.experience_level;
  const remoteLabel =
    REMOTE_MODE_OPTIONS.find((item) => item.value === preferences.remote_mode)?.label ??
    preferences.remote_mode;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!acceptPrivacy) {
      setConsentError('Please accept the Privacy & Data Notice to activate your agent.');
      return;
    }
    setConsentError(null);
    void onActivate(digestMode);
  };

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Choose your digest schedule &amp; activate
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Review your setup summary, pick how often you want email digests, and activate your
          internship agent.
        </p>
      </header>

      <fieldset className="space-y-2.5">
        <legend className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
          <Mail className="w-4 h-4 text-[#136299]" aria-hidden="true" />
          Digest schedule
        </legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {DIGEST_MODE_OPTIONS.map((option) => {
            const checked = digestMode === option.value;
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
                  name="digest_mode"
                  value={option.value}
                  checked={checked}
                  disabled={saving}
                  onChange={() => setDigestMode(option.value)}
                  className="mt-0.5 accent-[#136299]"
                />
                <span className="space-y-0.5">
                  <span className="block text-[13px] font-bold text-[#0f1c2b]">
                    {option.label}
                  </span>
                  <span className="block text-[11.5px] text-[#4a6080]">{option.detail}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <section aria-label="Setup summary" className="space-y-3">
        <h3 className="text-[15px] font-bold text-[#0f1c2b]">Your setup summary</h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                Profile
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => onJumpToStep(3)}
                className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <Pencil className="w-3 h-3" aria-hidden="true" />
                Edit
              </button>
            </div>
            <p className="text-[13px] font-bold text-[#0f1c2b] truncate">
              {profile.headline || 'No headline set yet'}
            </p>
            <p className="text-[12px] text-[#41474f]">
              {experienceLabel} &middot; {profile.skills.length} skills
            </p>
          </div>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                Job Interests
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => onJumpToStep(4)}
                className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <Pencil className="w-3 h-3" aria-hidden="true" />
                Edit
              </button>
            </div>
            <p className="text-[13px] font-bold text-[#0f1c2b] truncate">
              {preferences.target_roles.length > 0
                ? preferences.target_roles.slice(0, 3).join(', ')
                : 'Open to general internships'}
            </p>
            <p className="text-[12px] text-[#41474f]">
              {preferences.job_types.length > 0
                ? preferences.job_types.join(', ')
                : 'All job types'}{' '}
              &middot; {preferences.fields.length} fields
            </p>
          </div>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                Locations &amp; Work Mode
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => onJumpToStep(5)}
                className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <Pencil className="w-3 h-3" aria-hidden="true" />
                Edit
              </button>
            </div>
            <p className="text-[13px] font-bold text-[#0f1c2b]">{remoteLabel}</p>
            <p className="text-[12px] text-[#41474f] truncate">
              {preferences.locations.length > 0
                ? preferences.locations.join(', ')
                : 'Anywhere'}
            </p>
          </div>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-bold uppercase tracking-wider text-[#4a6080]">
                Sources &amp; Filters
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => onJumpToStep(6)}
                className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <Pencil className="w-3 h-3" aria-hidden="true" />
                Edit
              </button>
            </div>
            <p className="text-[13px] font-bold text-[#0f1c2b]">
              {preferences.enabled_sources.length} sources &middot;{' '}
              {preferences.watchlist_company_ids.length} watched companies
            </p>
            <p className="text-[12px] text-[#41474f]">
              Min score {preferences.min_quick_score}/100 &middot; Last {preferences.max_age_days}{' '}
              days
            </p>
          </div>
        </div>
      </section>

      <section className="bg-[#eef4ff] border border-[#c5d7ee] rounded-xl p-4 space-y-3">
        <div className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
          <ShieldCheck className="w-4 h-4 text-[#006b5c]" aria-hidden="true" />
          <span>Privacy confirmation</span>
        </div>

        <label className="flex items-start gap-2.5 cursor-pointer text-[13px] text-[#0f1c2b]">
          <input
            id="accept-privacy"
            type="checkbox"
            checked={acceptPrivacy}
            disabled={saving}
            onChange={(e) => {
              setAcceptPrivacy(e.target.checked);
              if (e.target.checked && consentError) {
                setConsentError(null);
              }
            }}
            className="mt-1 accent-[#136299]"
          />
          <span className="leading-relaxed">
            I have read and accept the{' '}
            <Link to="/privacy" className="font-semibold text-[#136299] hover:underline">
              Privacy &amp; Data Notice
            </Link>
            . I understand uploaded PDFs are deleted immediately and personal contact details are
            removed before AI review.
          </span>
        </label>

        {consentError && (
          <div
            role="alert"
            className="flex items-start gap-2 bg-[#ffdad6]/70 border border-[#ba1a1a]/30 text-[#93000a] rounded-lg p-3 text-[12.5px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{consentError}</span>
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

        <button type="submit" disabled={saving} className="btn-primary disabled:opacity-50">
          {saving ? (
            <>
              <Sparkles className="w-4 h-4 animate-pulse" aria-hidden="true" />
              Activating Agent...
            </>
          ) : (
            <>
              <CheckCircle2 className="w-4 h-4" aria-hidden="true" />
              Activate Agent
            </>
          )}
        </button>
      </div>
    </form>
  );
}
