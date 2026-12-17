import { useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  FileText,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';
import { uploadResume } from '../../lib/api';
import type { Profile, ResumeUploadResponse } from '../../types/api';
import { mapResumeUploadError } from './wizardConstants';

const MAX_RESUME_BYTES = 5 * 1024 * 1024;

export interface Step2ResumeProps {
  profile: Profile;
  saving: boolean;
  initialLlmStructured?: boolean;
  onUploaded: (result: ResumeUploadResponse) => void;
  onNext: () => Promise<void>;
  onBack: () => void;
  onSkip: () => Promise<void>;
}

export function Step2Resume({
  profile,
  saving,
  initialLlmStructured,
  onUploaded,
  onNext,
  onBack,
  onSkip,
}: Step2ResumeProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const uploadingRef = useRef(false);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [lastUpload, setLastUpload] = useState<ResumeUploadResponse | null>(null);

  const handleSelectedFile = async (file: File | undefined | null) => {
    if (!file || uploading || saving || uploadingRef.current) {
      return;
    }
    setUploadError(null);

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
        'That PDF file is empty. Please choose another file or build your profile manually.',
      );
      return;
    }

    if (file.size > MAX_RESUME_BYTES) {
      setUploadError(
        'That file is larger than 5 MB. Please upload a smaller PDF or build your profile manually.',
      );
      return;
    }

    uploadingRef.current = true;
    setUploading(true);
    try {
      const response = await uploadResume(file);
      setLastUpload(response);
      onUploaded(response);
    } catch (err) {
      setUploadError(mapResumeUploadError(err));
    } finally {
      uploadingRef.current = false;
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

  const hasExtractedProfile = Boolean(lastUpload || profile.has_resume);
  const isLlmStructured = lastUpload ? lastUpload.llm_structured : Boolean(initialLlmStructured);
  const busy = uploading || saving;

  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <h2 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
          Upload your resume (optional)
        </h2>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Upload a text-based PDF (up to 5 MB and 10 pages) to pre-fill your skills, education,
          and experience, or skip straight to building your profile manually.
        </p>
      </header>

      <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 flex items-start gap-3">
        <ShieldCheck className="w-4 h-4 text-[#006b5c] shrink-0 mt-0.5" aria-hidden="true" />
        <p className="text-[12.5px] text-[#41474f] leading-relaxed">
          <strong>Deleted immediately after parsing:</strong> Your PDF is removed from disk as soon
          as text extraction finishes — we never keep the original file. Personal contact details
          (email, phone, address, links) are stripped before any AI structuring.
        </p>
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

      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) {
            setDragging(true);
          }
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`border-2 border-dashed rounded-2xl p-6 sm:p-8 text-center transition-colors ${
          dragging
            ? 'border-[#136299] bg-[#e4efff]/60'
            : 'border-[#d4dde8] bg-[#f8f9ff] hover:border-[#5b9bd5]'
        }`}
      >
        <input
          ref={fileInputRef}
          id="resume-pdf-input"
          type="file"
          accept=".pdf,application/pdf"
          disabled={busy}
          onChange={handleFileChange}
          className="sr-only"
        />

        <div className="mx-auto w-11 h-11 rounded-xl bg-[#e4efff] text-[#136299] flex items-center justify-center mb-3">
          <Upload className="w-5 h-5" aria-hidden="true" />
        </div>

        <p className="text-[14px] font-bold text-[#0f1c2b] mb-1">
          {uploading ? 'Extracting your resume details...' : 'Drop your PDF resume here'}
        </p>
        <p className="text-[12px] text-[#4a6080] mb-4">
          PDF only &middot; Maximum 5 MB &middot; Up to 10 pages
        </p>

        <label
          htmlFor="resume-pdf-input"
          className={`btn-secondary inline-flex ${
            busy ? 'opacity-50 pointer-events-none' : 'cursor-pointer'
          }`}
        >
          <FileText className="w-4 h-4" aria-hidden="true" />
          {uploading ? 'Processing PDF...' : hasExtractedProfile ? 'Upload a different PDF' : 'Choose PDF file'}
        </label>
      </div>

      {hasExtractedProfile && (
        <div className="bg-[#8df5df]/30 border border-[#006b5c]/30 rounded-xl p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-[13px] font-bold text-[#005045]">
              <CheckCircle2 className="w-4 h-4 text-[#006b5c]" aria-hidden="true" />
              <span>Resume details ready for review</span>
            </div>

            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#ffffff] border border-[#006b5c]/25 text-[11px] font-bold text-[#005045]">
              <Sparkles className="w-3 h-3" aria-hidden="true" />
              {isLlmStructured ? 'Extracted with AI' : 'Extracted automatically'}
            </span>
          </div>

          <div className="text-[12.5px] text-[#0f1c2b] space-y-1">
            {profile.headline && (
              <p>
                <span className="text-[#4a6080] font-semibold">Headline: </span>
                {profile.headline}
              </p>
            )}
            <p>
              <span className="text-[#4a6080] font-semibold">Detected skills: </span>
              {profile.skills.length > 0
                ? `${profile.skills.length} skills (${profile.skills.slice(0, 6).join(', ')}${
                    profile.skills.length > 6 ? ', ...' : ''
                  })`
                : 'None detected yet — you can add skills in the next step.'}
            </p>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-[#e4efff]">
        <button
          type="button"
          disabled={busy}
          onClick={onBack}
          className="btn-secondary disabled:opacity-50"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          Back
        </button>

        <div className="flex flex-wrap items-center gap-3">
          {hasExtractedProfile ? (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  void onSkip();
                }}
                className="btn-secondary disabled:opacity-50"
              >
                Skip for now
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  void onNext();
                }}
                className="btn-primary disabled:opacity-50"
              >
                {saving ? 'Saving...' : 'Review profile'}
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                void onSkip();
              }}
              className="btn-primary disabled:opacity-50"
            >
              Build my profile manually (Skip)
              <ArrowRight className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
