import { Link } from 'react-router-dom';
import {
  ArrowRight,
  CheckCircle2,
  Compass,
  Info,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

export interface Step1WelcomeProps {
  name: string | null;
  email: string;
  saving: boolean;
  onNext: () => Promise<void>;
  onSkip: () => Promise<void>;
}

export function Step1Welcome({
  name,
  email,
  saving,
  onNext,
  onSkip,
}: Step1WelcomeProps) {
  const greetingName = name?.trim() || email;

  return (
    <div className="space-y-6">
      <header className="space-y-2.5">
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#8df5df]/50 text-[#005045] text-[12px] font-bold">
          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
          Invite confirmed
        </div>
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Welcome, {greetingName}
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Let&apos;s personalize your internship agent in a couple of minutes. You can skip any
          step and adjust your settings anytime later.
        </p>
      </header>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
            <Sparkles className="w-4 h-4 text-[#136299]" aria-hidden="true" />
            <span>Twice-daily scans</span>
          </div>
          <p className="text-[12px] text-[#41474f] leading-relaxed">
            Your agent checks verified sources at 9:00 AM and 9:00 PM IST and ranks matches for
            you.
          </p>
        </div>

        <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
            <Compass className="w-4 h-4 text-[#006b5c]" aria-hidden="true" />
            <span>Tailored to you</span>
          </div>
          <p className="text-[12px] text-[#41474f] leading-relaxed">
            Upload a PDF resume or enter your skills manually, then pick roles, locations, and
            filters.
          </p>
        </div>

        <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
            <ShieldCheck className="w-4 h-4 text-[#136299]" aria-hidden="true" />
            <span>Private by design</span>
          </div>
          <p className="text-[12px] text-[#41474f] leading-relaxed">
            Your data stays strictly isolated to your account and can be exported or deleted
            anytime.
          </p>
        </div>
      </div>

      <section
        aria-label="Source coverage notice"
        className="bg-[#eef4ff] border border-[#c5d7ee] rounded-xl p-4 flex items-start gap-3"
      >
        <Info className="w-4 h-4 text-[#136299] shrink-0 mt-0.5" aria-hidden="true" />
        <div className="space-y-1 text-[12.5px] text-[#0f1c2b]">
          <p className="font-bold">We search company career pages and job APIs, not every site.</p>
          <p className="text-[#41474f] leading-relaxed">
            Some large employers host openings on closed portals without public feeds and may not
            appear automatically. You can follow verified companies in Step 6 and manage sources
            anytime.
          </p>
        </div>
      </section>

      <section
        aria-label="Privacy summary"
        className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-2"
      >
        <div className="flex items-center gap-2 text-[13px] font-bold text-[#0f1c2b]">
          <ShieldCheck className="w-4 h-4 text-[#006b5c]" aria-hidden="true" />
          <h3>How we handle your resume &amp; data</h3>
        </div>
        <ul className="list-disc pl-5 space-y-1 text-[12.5px] text-[#41474f] leading-relaxed">
          <li>
            Uploaded resume PDFs are <strong>deleted immediately</strong> after text extraction.
          </li>
          <li>
            Personal contact details (email, phone, address, links) are stripped before any AI
            structuring or match review.
          </li>
          <li>You can pause digests, export your data, or delete your account anytime.</li>
        </ul>
        <p className="pt-1">
          <Link to="/privacy" className="text-[12px] font-semibold text-[#136299] hover:underline">
            Read the full Privacy &amp; Data Notice
          </Link>
        </p>
      </section>

      <div className="flex flex-wrap items-center justify-end gap-3 pt-4 border-t border-[#e4efff]">
        <button
          type="button"
          disabled={saving}
          onClick={() => {
            void onSkip();
          }}
          className="btn-secondary disabled:opacity-50"
        >
          Skip intro
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => {
            void onNext();
          }}
          className="btn-primary disabled:opacity-50"
        >
          {saving ? 'Saving...' : 'Get started'}
          <ArrowRight className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
