import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { ArrowLeft, ArrowRight, Plus, Trash2 } from 'lucide-react';
import type { ExperienceLevel, Profile, ProfileUpdateRequest } from '../../types/api';
import { TagInput } from './TagInput';
import {
  EXPERIENCE_LEVEL_OPTIONS,
  dedupeStrings,
  entryToSummary,
  summaryToEntry,
} from './wizardConstants';

export interface Step3ProfileReviewProps {
  profile: Profile;
  saving: boolean;
  onSaveAndNext: (payload: ProfileUpdateRequest) => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

export function Step3ProfileReview({
  profile,
  saving,
  onSaveAndNext,
  onBack,
  onSkip,
}: Step3ProfileReviewProps) {
  const [headline, setHeadline] = useState(profile.headline ?? '');
  const [experienceLevel, setExperienceLevel] = useState<ExperienceLevel>(
    profile.experience_level || 'intern',
  );
  const [skills, setSkills] = useState<string[]>(() => dedupeStrings(profile.skills));
  const [educationItems, setEducationItems] = useState<string[]>(() =>
    profile.education.map(entryToSummary).filter(Boolean),
  );
  const [experienceItems, setExperienceItems] = useState<string[]>(() =>
    profile.experience.map(entryToSummary).filter(Boolean),
  );
  const [eduDraft, setEduDraft] = useState('');
  const [expDraft, setExpDraft] = useState('');

  const addEducation = () => {
    const trimmed = eduDraft.trim();
    if (!trimmed) {
      return;
    }
    setEducationItems((prev) => [...prev, trimmed]);
    setEduDraft('');
  };

  const addExperience = () => {
    const trimmed = expDraft.trim();
    if (!trimmed) {
      return;
    }
    setExperienceItems((prev) => [...prev, trimmed]);
    setExpDraft('');
  };

  const handleEduKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addEducation();
    }
  };

  const handleExpKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addExperience();
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const pendingEdu = eduDraft.trim();
    const pendingExp = expDraft.trim();
    const finalEducation = (
      pendingEdu ? [...educationItems, pendingEdu] : educationItems
    )
      .map((item) => item.trim())
      .filter(Boolean)
      .map(summaryToEntry);
    const finalExperience = (
      pendingExp ? [...experienceItems, pendingExp] : experienceItems
    )
      .map((item) => item.trim())
      .filter(Boolean)
      .map(summaryToEntry);

    void onSaveAndNext({
      headline: headline.trim() || null,
      experience_level: experienceLevel,
      skills: dedupeStrings(skills),
      education: finalEducation,
      experience: finalExperience,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Review your profile
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Confirm your headline, experience level, skills, education, and experience. We use these
          details (without any personal contact info) to rank internship matches.
        </p>
      </header>

      <div className="space-y-2">
        <label htmlFor="profile-headline" className="block text-[13px] font-bold text-[#0f1c2b]">
          Profile headline
        </label>
        <input
          id="profile-headline"
          type="text"
          maxLength={255}
          disabled={saving}
          value={headline}
          onChange={(e) => setHeadline(e.target.value)}
          placeholder="e.g. Computer Science student seeking Summer Software Engineering internships"
          className="w-full px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
        />
      </div>

      <fieldset className="space-y-2">
        <legend className="text-[13px] font-bold text-[#0f1c2b]">Experience level</legend>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {EXPERIENCE_LEVEL_OPTIONS.map((option) => {
            const checked = experienceLevel === option.value;
            return (
              <label
                key={option.value}
                className={`flex items-start gap-2.5 p-3 rounded-xl border cursor-pointer transition-colors ${
                  checked
                    ? 'bg-[#eef4ff] border-[#136299]'
                    : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                }`}
              >
                <input
                  type="radio"
                  name="experience_level"
                  value={option.value}
                  checked={checked}
                  disabled={saving}
                  onChange={() => setExperienceLevel(option.value)}
                  className="mt-0.5 accent-[#136299]"
                />
                <span className="space-y-0.5">
                  <span className="block text-[13px] font-bold text-[#0f1c2b]">
                    {option.label}
                  </span>
                  <span className="block text-[11.5px] text-[#4a6080]">{option.hint}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <TagInput
        id="profile-skills-input"
        label="Skills"
        value={skills}
        onChange={setSkills}
        placeholder="e.g. Python, React, SQL, Figma"
        helperText="Press Enter or click Add after each skill. Duplicates are removed automatically."
        maxItems={50}
        maxLength={80}
        disabled={saving}
        addButtonLabel="Add skill"
      />

      <div className="space-y-2.5">
        <label htmlFor="education-add-input" className="block text-[13px] font-bold text-[#0f1c2b]">
          Education
        </label>
        <div className="flex gap-2">
          <input
            id="education-add-input"
            type="text"
            disabled={saving}
            value={eduDraft}
            onChange={(e) => setEduDraft(e.target.value)}
            onKeyDown={handleEduKeyDown}
            placeholder="e.g. B.S. Computer Science, State University (Expected 2027)"
            className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
          />
          <button
            type="button"
            disabled={saving || !eduDraft.trim()}
            onClick={addEducation}
            className="btn-secondary shrink-0 disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            Add
          </button>
        </div>

        {educationItems.length > 0 && (
          <ul className="space-y-2" aria-label="Education entries">
            {educationItems.map((item, idx) => (
              <li key={`edu-${idx}`} className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label={`Education entry ${idx + 1}`}
                  disabled={saving}
                  value={item}
                  onChange={(e) => {
                    const next = [...educationItems];
                    next[idx] = e.target.value;
                    setEducationItems(next);
                  }}
                  className="flex-1 px-3 py-2 rounded-lg bg-[#f4f7fb] border border-[#d4dde8] text-[12.5px] text-[#0f1c2b] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
                />
                <button
                  type="button"
                  disabled={saving}
                  aria-label={`Remove education entry ${idx + 1}`}
                  onClick={() =>
                    setEducationItems((prev) => prev.filter((_, itemIdx) => itemIdx !== idx))
                  }
                  className="btn-secondary px-2.5 py-2 text-[#ba1a1a] hover:bg-[#ffdad6]/40"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-2.5">
        <label htmlFor="experience-add-input" className="block text-[13px] font-bold text-[#0f1c2b]">
          Experience &amp; Projects
        </label>
        <div className="flex gap-2">
          <input
            id="experience-add-input"
            type="text"
            disabled={saving}
            value={expDraft}
            onChange={(e) => setExpDraft(e.target.value)}
            onKeyDown={handleExpKeyDown}
            placeholder="e.g. Built REST API & React dashboard for campus club (Summer 2025)"
            className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
          />
          <button
            type="button"
            disabled={saving || !expDraft.trim()}
            onClick={addExperience}
            className="btn-secondary shrink-0 disabled:opacity-50"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            Add
          </button>
        </div>

        {experienceItems.length > 0 && (
          <ul className="space-y-2" aria-label="Experience entries">
            {experienceItems.map((item, idx) => (
              <li key={`exp-${idx}`} className="flex items-center gap-2">
                <input
                  type="text"
                  aria-label={`Experience entry ${idx + 1}`}
                  disabled={saving}
                  value={item}
                  onChange={(e) => {
                    const next = [...experienceItems];
                    next[idx] = e.target.value;
                    setExperienceItems(next);
                  }}
                  className="flex-1 px-3 py-2 rounded-lg bg-[#f4f7fb] border border-[#d4dde8] text-[12.5px] text-[#0f1c2b] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
                />
                <button
                  type="button"
                  disabled={saving}
                  aria-label={`Remove experience entry ${idx + 1}`}
                  onClick={() =>
                    setExperienceItems((prev) => prev.filter((_, itemIdx) => itemIdx !== idx))
                  }
                  className="btn-secondary px-2.5 py-2 text-[#ba1a1a] hover:bg-[#ffdad6]/40"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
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
