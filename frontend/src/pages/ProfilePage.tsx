import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  AlertCircle,
  CheckCircle2,
  FileText,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  UserCheck,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import { ApiError, getProfile, updateProfile, uploadResume } from '../lib/api';
import type { ExperienceLevel, Profile, ResumeUploadResponse } from '../types/api';
import { TagInput } from './onboarding/TagInput';
import {
  EXPERIENCE_LEVEL_OPTIONS,
  createDefaultProfile,
  dedupeStrings,
  entryToSummary,
  mapResumeUploadError,
  summaryToEntry,
} from './onboarding/wizardConstants';

const MAX_RESUME_BYTES = 5 * 1024 * 1024;

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) {
    return err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export function ProfilePage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [profile, setProfile] = useState<Profile>(() => createDefaultProfile());
  const [headline, setHeadline] = useState('');
  const [experienceLevel, setExperienceLevel] = useState<ExperienceLevel>('intern');
  const [skills, setSkills] = useState<string[]>([]);
  const [educationItems, setEducationItems] = useState<string[]>([]);
  const [experienceItems, setExperienceItems] = useState<string[]>([]);
  const [eduDraft, setEduDraft] = useState('');
  const [expDraft, setExpDraft] = useState('');

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState<string | null>(null);

  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [lastUpload, setLastUpload] = useState<ResumeUploadResponse | null>(null);

  const applyProfileState = useCallback((next: Profile) => {
    setProfile(next);
    setHeadline(next.headline ?? '');
    setExperienceLevel(next.experience_level || 'intern');
    setSkills(dedupeStrings(next.skills));
    setEducationItems(next.education.map(entryToSummary).filter(Boolean));
    setExperienceItems(next.experience.map(entryToSummary).filter(Boolean));
  }, []);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await getProfile();
      applyProfileState(data);
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Could not load your profile right now.'));
    } finally {
      setLoading(false);
    }
  }, [applyProfileState]);

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  const handleSelectedFile = async (file: File | undefined | null) => {
    if (!file) {
      return;
    }
    setUploadError(null);
    setSaveSuccess(null);

    const isPdfMime = file.type === 'application/pdf';
    const isPdfName = file.name.toLowerCase().endsWith('.pdf');
    if (!isPdfMime && !isPdfName) {
      setUploadError(
        'Please choose a PDF file (.pdf). Other document formats are not supported.',
      );
      return;
    }

    if (file.size === 0) {
      setUploadError(
        'That PDF file is empty. Please choose another PDF or update your profile fields below.',
      );
      return;
    }

    if (file.size > MAX_RESUME_BYTES) {
      setUploadError(
        'That file is larger than 5 MB. Please upload a smaller PDF or edit your profile manually.',
      );
      return;
    }

    setUploading(true);
    try {
      const uploaded = await uploadResume(file);
      setLastUpload(uploaded);
      applyProfileState(uploaded);
      setEduDraft('');
      setExpDraft('');
    } catch (err) {
      setUploadError(mapResumeUploadError(err));
    } finally {
      setUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
    }
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    void handleSelectedFile(file);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (uploading || saving) {
      return;
    }
    const file = event.dataTransfer.files?.[0];
    void handleSelectedFile(file);
  };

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

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaveError(null);
    setSaveSuccess(null);

    const pendingEdu = eduDraft.trim();
    const pendingExp = expDraft.trim();
    const nextEducation = (pendingEdu ? [...educationItems, pendingEdu] : educationItems)
      .map((item) => item.trim())
      .filter(Boolean);
    const nextExperience = (pendingExp ? [...experienceItems, pendingExp] : experienceItems)
      .map((item) => item.trim())
      .filter(Boolean);

    setSaving(true);
    try {
      const updated = await updateProfile({
        headline: headline.trim() || null,
        experience_level: experienceLevel,
        skills: dedupeStrings(skills),
        education: nextEducation.map(summaryToEntry),
        experience: nextExperience.map(summaryToEntry),
      });
      applyProfileState(updated);
      setEduDraft('');
      setExpDraft('');
      setSaveSuccess(
        'Profile saved. Future job matches will use these updated details.',
      );
    } catch (err) {
      setSaveError(extractErrorMessage(err, 'Could not save your profile right now.'));
    } finally {
      setSaving(false);
    }
  };

  const busy = uploading || saving;

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto space-y-5" aria-busy="true" aria-label="Loading profile">
        <p className="text-[13px] text-[#4a6080]">Loading your candidate profile...</p>
        <SkeletonCard variant="panel" count={2} />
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
              <h1 className="text-[18px] font-bold text-[#0f1c2b]">Unable to load profile</h1>
              <p className="text-[13px] text-[#4a6080]">{loadError}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              void loadProfile();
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
      <header className="space-y-1.5">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#e4efff] text-[#136299] text-[11.5px] font-bold">
          <UserCheck className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Candidate Profile &amp; Resume</span>
        </div>
        <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">Profile</h1>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Keep your skills, experience level, education, and background up to date, or upload a
          fresh resume PDF to refresh your profile automatically.
        </p>
      </header>

      <section
        aria-label="Replace resume PDF"
        className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">Upload or replace resume PDF</h2>
            <p className="text-[12.5px] text-[#4a6080]">
              Text-based PDFs up to 5 MB and 10 pages are supported.
            </p>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11.5px] font-bold border ${
              profile.has_resume
                ? 'bg-[#8df5df]/40 border-[#006b5c]/30 text-[#005045]'
                : 'bg-[#f4f7fb] border-[#d4dde8] text-[#4a6080]'
            }`}
          >
            <FileText className="w-3.5 h-3.5" aria-hidden="true" />
            {profile.has_resume
              ? 'Resume text on file (original PDF deleted)'
              : 'No resume uploaded yet'}
          </span>
        </div>

        <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 flex items-start gap-3">
          <ShieldCheck className="w-4 h-4 text-[#006b5c] shrink-0 mt-0.5" aria-hidden="true" />
          <div className="text-[12.5px] text-[#41474f] leading-relaxed space-y-1">
            <p>
              <strong>Overwrites previous extracted details:</strong> Uploading a new resume
              replaces your old stored resume text and overwrites your extracted headline,
              experience level, skills, education, and experience fields below.
            </p>
            <p>
              <strong>Uploaded PDFs are never kept:</strong> Your PDF file is deleted from disk
              immediately after text extraction finishes, and personal contact details (email,
              phone, address, links) are stripped before any AI structuring.
            </p>
          </div>
        </div>

        {uploadError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{uploadError}</span>
          </div>
        )}

        {lastUpload && (
          <div
            role="status"
            className="bg-[#8df5df]/30 border border-[#006b5c]/30 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-2"
          >
            <div className="flex items-center gap-2 text-[13px] font-medium text-[#005045]">
              <CheckCircle2 className="w-4 h-4 text-[#006b5c] shrink-0" aria-hidden="true" />
              <span>
                Resume parsed and profile fields updated below. Original PDF was deleted
                immediately.
              </span>
            </div>
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#ffffff] border border-[#006b5c]/25 text-[11px] font-bold text-[#005045]">
              <Sparkles className="w-3 h-3" aria-hidden="true" />
              {lastUpload.llm_structured ? 'Extracted with AI' : 'Extracted automatically'}
            </span>
          </div>
        )}

        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!busy) {
              setDragging(true);
            }
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`border-2 border-dashed rounded-2xl p-6 text-center transition-colors ${
            dragging
              ? 'border-[#136299] bg-[#e4efff]/60'
              : 'border-[#d4dde8] bg-[#f8f9ff] hover:border-[#5b9bd5]'
          }`}
        >
          <input
            ref={fileInputRef}
            id="profile-resume-pdf-input"
            type="file"
            accept=".pdf,application/pdf"
            disabled={busy}
            onChange={handleFileChange}
            className="sr-only"
          />
          <div className="mx-auto w-10 h-10 rounded-xl bg-[#e4efff] text-[#136299] flex items-center justify-center mb-2.5">
            <Upload className="w-5 h-5" aria-hidden="true" />
          </div>
          <p className="text-[13.5px] font-bold text-[#0f1c2b] mb-1">
            {uploading ? 'Extracting text from your PDF...' : 'Drop a new PDF resume here'}
          </p>
          <p className="text-[12px] text-[#4a6080] mb-3.5">
            PDF only &middot; Maximum 5 MB &middot; Up to 10 pages
          </p>
          <label
            htmlFor="profile-resume-pdf-input"
            className={`btn-secondary inline-flex ${
              busy ? 'opacity-50 pointer-events-none' : 'cursor-pointer'
            }`}
          >
            <FileText className="w-4 h-4" aria-hidden="true" />
            {uploading
              ? 'Processing PDF...'
              : profile.has_resume
                ? 'Upload replacement PDF'
                : 'Choose PDF file'}
          </label>
        </div>
      </section>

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

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-6"
      >
        <div className="space-y-1">
          <h2 className="text-[16px] font-bold text-[#0f1c2b]">Profile details</h2>
          <p className="text-[12.5px] text-[#4a6080]">
            Edit any field directly. Saving updates your matching digest without storing any contact
            information.
          </p>
        </div>

        <div className="space-y-2">
          <label htmlFor="profile-page-headline" className="block text-[13px] font-bold text-[#0f1c2b]">
            Headline
          </label>
          <input
            id="profile-page-headline"
            type="text"
            maxLength={255}
            disabled={busy}
            value={headline}
            onChange={(e) => setHeadline(e.target.value)}
            placeholder="e.g. Computer Science student seeking Software Engineering internships"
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
                    name="profile_experience_level"
                    value={option.value}
                    checked={checked}
                    disabled={busy}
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
          id="profile-page-skills"
          label="Skills"
          value={skills}
          onChange={setSkills}
          placeholder="e.g. Python, React, SQL, Figma"
          helperText="Press Enter or click Add after each skill. Duplicates are removed automatically."
          maxItems={50}
          maxLength={80}
          disabled={busy}
          addButtonLabel="Add skill"
        />

        <div className="space-y-2.5">
          <label
            htmlFor="profile-education-input"
            className="block text-[13px] font-bold text-[#0f1c2b]"
          >
            Education
          </label>
          <div className="flex gap-2">
            <input
              id="profile-education-input"
              type="text"
              disabled={busy}
              value={eduDraft}
              onChange={(e) => setEduDraft(e.target.value)}
              onKeyDown={handleEduKeyDown}
              placeholder="e.g. B.S. Computer Science, State University (Expected 2027)"
              className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
            />
            <button
              type="button"
              disabled={busy || !eduDraft.trim()}
              onClick={addEducation}
              className="btn-secondary shrink-0 disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              Add
            </button>
          </div>

          {educationItems.length > 0 && (
            <ul className="space-y-2" aria-label="Education summaries">
              {educationItems.map((item, idx) => (
                <li key={`edu-${idx}`} className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label={`Education summary ${idx + 1}`}
                    disabled={busy}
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
                    disabled={busy}
                    aria-label={`Remove education summary ${idx + 1}`}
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
          <label
            htmlFor="profile-experience-input"
            className="block text-[13px] font-bold text-[#0f1c2b]"
          >
            Experience &amp; Projects
          </label>
          <div className="flex gap-2">
            <input
              id="profile-experience-input"
              type="text"
              disabled={busy}
              value={expDraft}
              onChange={(e) => setExpDraft(e.target.value)}
              onKeyDown={handleExpKeyDown}
              placeholder="e.g. Built REST API & React dashboard for campus club (Summer 2025)"
              className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
            />
            <button
              type="button"
              disabled={busy || !expDraft.trim()}
              onClick={addExperience}
              className="btn-secondary shrink-0 disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              Add
            </button>
          </div>

          {experienceItems.length > 0 && (
            <ul className="space-y-2" aria-label="Experience summaries">
              {experienceItems.map((item, idx) => (
                <li key={`exp-${idx}`} className="flex items-center gap-2">
                  <input
                    type="text"
                    aria-label={`Experience summary ${idx + 1}`}
                    disabled={busy}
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
                    disabled={busy}
                    aria-label={`Remove experience summary ${idx + 1}`}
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
          <p className="text-[12px] text-[#4a6080]">
            {profile.updated_at
              ? `Last updated: ${new Date(profile.updated_at).toLocaleString()}`
              : 'Not saved yet'}
          </p>
          <button type="submit" disabled={busy} className="btn-primary disabled:opacity-50">
            <Save className="w-4 h-4" aria-hidden="true" />
            {saving ? 'Saving profile...' : 'Save profile'}
          </button>
        </div>
      </form>
    </div>
  );
}
