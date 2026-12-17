import { ApiError } from '../../lib/api';
import type {
  DigestMode,
  ExperienceLevel,
  Preferences,
  Profile,
  ProfileEntry,
  RemoteMode,
} from '../../types/api';

export type WizardStepNumber = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

export interface WizardStepMeta {
  step: WizardStepNumber;
  shortLabel: string;
  title: string;
}

export const WIZARD_STEPS: readonly WizardStepMeta[] = [
  { step: 1, shortLabel: 'Welcome', title: 'Welcome & Privacy' },
  { step: 2, shortLabel: 'Resume', title: 'Upload Resume' },
  { step: 3, shortLabel: 'Profile', title: 'Profile Review' },
  { step: 4, shortLabel: 'Interests', title: 'Job Interests' },
  { step: 5, shortLabel: 'Locations', title: 'Work Mode & Locations' },
  { step: 6, shortLabel: 'Sources', title: 'Sources & Watchlist' },
  { step: 7, shortLabel: 'Filters', title: 'Match Filters' },
  { step: 8, shortLabel: 'Activate', title: 'Review & Activate' },
];

export const EXPERIENCE_LEVEL_OPTIONS: readonly {
  value: ExperienceLevel;
  label: string;
  hint: string;
}[] = [
  {
    value: 'intern',
    label: 'Internship / Student',
    hint: 'Currently studying or seeking an internship',
  },
  {
    value: 'entry',
    label: 'Entry-Level / New Grad',
    hint: 'Recent graduate or 0–2 years experience',
  },
  {
    value: 'mid',
    label: 'Mid-Level',
    hint: '2–5 years of experience',
  },
  {
    value: 'senior',
    label: 'Senior',
    hint: '5+ years of experience',
  },
];

export const JOB_TYPE_PRESETS: readonly string[] = [
  'Internship',
  'Co-op',
  'Full-time',
  'Part-time',
  'Contract',
];

export const TARGET_ROLE_SUGGESTIONS: readonly string[] = [
  'Software Engineer Intern',
  'Data Analyst Intern',
  'Machine Learning Intern',
  'Product Management Intern',
  'UI/UX Design Intern',
  'Business Analyst Intern',
  'Marketing Intern',
  'Finance Intern',
];

export const FIELD_PRESETS: readonly string[] = [
  'Software & Engineering',
  'AI & Data Science',
  'Product & Design',
  'Finance & Consulting',
  'Marketing & Growth',
  'Operations & Strategy',
];

export const REMOTE_MODE_OPTIONS: readonly {
  value: RemoteMode;
  label: string;
  description: string;
}[] = [
  {
    value: 'any',
    label: 'Any work mode',
    description: 'Include remote, hybrid, and on-site opportunities',
  },
  {
    value: 'remote',
    label: 'Remote only',
    description: 'Only roles that allow working from anywhere',
  },
  {
    value: 'hybrid',
    label: 'Hybrid',
    description: 'Mix of remote and in-office collaboration',
  },
  {
    value: 'onsite',
    label: 'On-site',
    description: 'In-person roles at company offices',
  },
];

export const LOCATION_PRESETS: readonly string[] = [
  'Remote',
  'Bengaluru',
  'Mumbai',
  'Delhi NCR',
  'Hyderabad',
  'Pune',
  'United States',
  'San Francisco',
  'New York',
  'London',
];

export const MAX_AGE_OPTIONS: readonly { value: number; label: string }[] = [
  { value: 3, label: 'Last 3 days' },
  { value: 7, label: 'Last 7 days (Recommended)' },
  { value: 14, label: 'Last 14 days' },
  { value: 30, label: 'Last 30 days' },
];

export const DIGEST_MODE_OPTIONS: readonly {
  value: DigestMode;
  label: string;
  detail: string;
}[] = [
  {
    value: 'both',
    label: 'Twice daily (Recommended)',
    detail: '9:00 AM & 9:00 PM IST emails plus your in-app inbox',
  },
  {
    value: 'morning',
    label: 'Morning only',
    detail: '9:00 AM IST email digest plus your in-app inbox',
  },
  {
    value: 'evening',
    label: 'Evening only',
    detail: '9:00 PM IST email digest plus your in-app inbox',
  },
  {
    value: 'off',
    label: 'In-app inbox only',
    detail: 'No digest emails — check your matches whenever you sign in',
  },
];

export const SOURCE_KIND_LABELS: Record<string, string> = {
  ats_api: 'Company ATS',
  jsonld: 'Career Pages',
  aggregator_api: 'Job API',
  feed: 'Curated List',
};

export function clampWizardStep(step: number | null | undefined): WizardStepNumber {
  if (typeof step !== 'number' || Number.isNaN(step) || step <= 1) {
    return 1;
  }
  if (step >= 8) {
    return 8;
  }
  return Math.floor(step) as WizardStepNumber;
}

export function createDefaultProfile(userId = ''): Profile {
  return {
    user_id: userId,
    headline: null,
    skills: [],
    education: [],
    experience: [],
    experience_level: 'intern',
    resume_hash: null,
    has_resume: false,
    profile_digest: null,
    updated_at: null,
  };
}

export function createDefaultPreferences(): Preferences {
  return {
    job_types: [],
    target_roles: [],
    fields: [],
    include_keywords: [],
    exclude_keywords: [],
    exclude_companies: [],
    locations: [],
    remote_mode: 'any',
    min_stipend: null,
    max_age_days: 7,
    min_quick_score: 40,
    enabled_sources: [],
    watchlist_company_ids: [],
    muted_company_ids: [],
    digest_mode: 'both',
    updated_at: null,
  };
}

export function dedupeStrings(values: readonly string[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const raw of values) {
    const trimmed = raw.trim();
    if (!trimmed) {
      continue;
    }
    const lower = trimmed.toLowerCase();
    if (!seen.has(lower)) {
      seen.add(lower);
      result.push(trimmed);
    }
  }
  return result;
}

export function entryToSummary(entry: ProfileEntry): string {
  if (typeof entry.summary === 'string' && entry.summary.trim()) {
    return entry.summary.trim();
  }
  const parts = Object.values(entry)
    .filter((val): val is string => typeof val === 'string' && val.trim().length > 0)
    .map((val) => val.trim());
  return parts.join(' — ');
}

export function summaryToEntry(summary: string): ProfileEntry {
  return { summary: summary.trim() };
}

export function mapResumeUploadError(err: unknown): string {
  if (err instanceof ApiError) {
    const lower = err.message.toLowerCase();
    if (err.status === 429) {
      return 'Too many resume uploads in a short time. Please wait a few minutes or build your profile manually.';
    }
    if (err.status === 408 || lower.includes('timeout')) {
      return 'Reading that PDF took too long. Try a simpler text-based PDF or build your profile manually.';
    }
    if (err.status === 413 || lower.includes('5 mb') || lower.includes('exceeds maximum')) {
      return 'That file is larger than 5 MB. Please upload a smaller PDF or build your profile manually.';
    }
    if (lower.includes('readable text') || lower.includes('scanned')) {
      return 'We could not read text from that PDF. Make sure it is a text-based PDF (not a scanned image) or build your profile manually.';
    }
    if (lower.includes('page') || lower.includes('%pdf') || lower.includes('corrupt')) {
      return `${err.message}. You can try another PDF (up to 10 pages) or build your profile manually.`;
    }
    if (err.message) {
      return err.message;
    }
  }
  return 'We could not process that PDF right now. Please try again or build your profile manually.';
}
