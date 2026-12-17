import { useContext } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Database,
  Download,
  FileX2,
  KeyRound,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { AuthContext } from '../context/authContextValue';

export function PrivacyPage() {
  const navigate = useNavigate();
  const auth = useContext(AuthContext);

  const isActiveUser = Boolean(
    auth?.session &&
      auth?.me &&
      auth.me.status !== 'pending' &&
      auth.me.status !== 'banned',
  );
  const returnPath = isActiveUser ? '/matches' : '/login';
  const returnLabel = isActiveUser ? 'Go to Matches' : 'Back to Sign In';

  return (
    <div className="min-h-screen bg-[#eef2f7] py-10 px-4 text-[#0f1c2b]">
      <div className="max-w-3xl mx-auto bg-[#ffffff] rounded-2xl border border-[#d4dde8] p-6 sm:p-8 shadow-sm space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#e4efff]">
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="btn-secondary"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            Back
          </button>
          <Link to={returnPath} className="btn-primary no-underline">
            {returnLabel}
          </Link>
        </div>

        <header className="space-y-2">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#e4efff] text-[#136299] text-[12px] font-bold">
            <ShieldCheck className="w-4 h-4" aria-hidden="true" />
            Plain-Language Privacy Notice
          </div>
          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
            Privacy &amp; Data Notice
          </h1>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">
            Here is a clear, jargon-free explanation of what information Autonomous Internship
            Agent stores, how your resume and AI reviews are protected, and how you stay in full
            control of your data.
          </p>
        </header>

        <section className="space-y-4">
          <article className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 sm:p-5 space-y-1.5">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#0f1c2b]">
              <Database className="w-4 h-4 text-[#136299]" aria-hidden="true" />
              <h2>1. What we store</h2>
            </div>
            <p className="text-[13px] text-[#41474f] leading-relaxed">
              We store your Google Sign-In name and email, your structured profile details
              (headline, skills, education, and experience summary), your internship search
              preferences and company watchlist, your matched job cards and application tracker
              statuses, notification history, and daily AI review counts.
            </p>
          </article>

          <article className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 sm:p-5 space-y-1.5">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#0f1c2b]">
              <FileX2 className="w-4 h-4 text-[#006b5c]" aria-hidden="true" />
              <h2>2. Your PDF resume is deleted immediately</h2>
            </div>
            <p className="text-[13px] text-[#41474f] leading-relaxed">
              When you upload a PDF resume (up to 5 MB and 10 pages), we extract your text in a
              temporary file and <strong>permanently delete the PDF from disk immediately</strong>{' '}
              once parsing completes. We never keep or share your original PDF file.
            </p>
          </article>

          <article className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 sm:p-5 space-y-1.5">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#0f1c2b]">
              <ShieldCheck className="w-4 h-4 text-[#136299]" aria-hidden="true" />
              <h2>3. Contact details are removed before AI processing</h2>
            </div>
            <p className="text-[13px] text-[#41474f] leading-relaxed">
              Before any profile text is sent to an AI model for profile structuring or match
              review, personal contact details — including your email address, phone number,
              street address, and personal profile links — are automatically stripped.
            </p>
          </article>

          <article className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 sm:p-5 space-y-1.5">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#0f1c2b]">
              <KeyRound className="w-4 h-4 text-[#984623]" aria-hidden="true" />
              <h2>4. Encrypted keys &amp; strict account isolation</h2>
            </div>
            <p className="text-[13px] text-[#41474f] leading-relaxed">
              If you choose to add a personal Groq API key, it is encrypted at rest, redacted
              from server logs, and never returned in plain text. Every profile, preference,
              match, and notification is strictly isolated to your account.
            </p>
          </article>

          <article className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 sm:p-5 space-y-2">
            <div className="flex items-center gap-2 text-[14px] font-bold text-[#0f1c2b]">
              <Download className="w-4 h-4 text-[#136299]" aria-hidden="true" />
              <h2>5. Export or permanently delete your data anytime</h2>
            </div>
            <p className="text-[13px] text-[#41474f] leading-relaxed">
              You can pause digests, download a complete JSON copy of your stored data (never
              including secret keys), or permanently delete your account at any time from{' '}
              <strong>Account &rarr; Export my data</strong> and{' '}
              <strong>Account &rarr; Delete my account</strong>.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1 text-[12px] text-[#4a6080]">
              <span className="inline-flex items-center gap-1">
                <Trash2 className="w-3.5 h-3.5 text-[#ba1a1a]" aria-hidden="true" />
                Account deletion removes your profile, preferences, matches, notifications, and
                auth record while anonymizing aggregate token counts.
              </span>
            </div>
          </article>
        </section>
      </div>
    </div>
  );
}
