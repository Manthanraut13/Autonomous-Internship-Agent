import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  Mail,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Settings,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import { useAuth } from '../hooks/useAuth';
import {
  ApiError,
  deleteAccount,
  downloadAccountExport,
  getPreferences,
  pauseAccount,
  updatePreferences,
} from '../lib/api';
import type { DigestMode } from '../types/api';
import { DIGEST_MODE_OPTIONS } from './onboarding/wizardConstants';

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) {
    return err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export function AccountPage() {
  const { me, refreshMe, signOut } = useAuth();
  const navigate = useNavigate();

  const [loadingPrefs, setLoadingPrefs] = useState(true);
  const [prefsError, setPrefsError] = useState<string | null>(null);
  const [digestMode, setDigestMode] = useState<DigestMode>('both');

  const [togglingPause, setTogglingPause] = useState(false);
  const [pauseMessage, setPauseMessage] = useState<string | null>(null);
  const [pauseError, setPauseError] = useState<string | null>(null);

  const [savingDigest, setSavingDigest] = useState(false);
  const [digestSuccess, setDigestSuccess] = useState<string | null>(null);
  const [digestSaveError, setDigestSaveError] = useState<string | null>(null);

  const [exporting, setExporting] = useState(false);
  const [exportSuccess, setExportSuccess] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);

  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [confirmText, setConfirmText] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const loadPreferences = useCallback(async () => {
    setLoadingPrefs(true);
    setPrefsError(null);
    try {
      const prefs = await getPreferences();
      setDigestMode(prefs.digest_mode || 'both');
    } catch (err) {
      setPrefsError(extractErrorMessage(err, 'Could not load your digest preference right now.'));
    } finally {
      setLoadingPrefs(false);
    }
  }, []);

  useEffect(() => {
    void loadPreferences();
  }, [loadPreferences]);

  useEffect(() => {
    if (!deleteModalOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !deleting) {
        setDeleteModalOpen(false);
        setConfirmText('');
        setDeleteError(null);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [deleteModalOpen, deleting]);

  const isPaused = me?.status === 'paused';

  const handleTogglePause = async () => {
    setPauseError(null);
    setPauseMessage(null);
    setTogglingPause(true);
    try {
      const nextPaused = !isPaused;
      const result = await pauseAccount(nextPaused);
      await refreshMe();
      setPauseMessage(
        result.status === 'paused'
          ? 'Agent paused. Scheduled scans and digest emails are on hold until you resume.'
          : 'Agent resumed. Your next scheduled scan will run at 9:00 AM / 9:00 PM IST.',
      );
    } catch (err) {
      setPauseError(extractErrorMessage(err, 'Could not update your agent status right now.'));
    } finally {
      setTogglingPause(false);
    }
  };

  const handleSaveDigest = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setDigestSuccess(null);
    setDigestSaveError(null);
    setSavingDigest(true);
    try {
      const updated = await updatePreferences({ digest_mode: digestMode });
      setDigestMode(updated.digest_mode);
      setDigestSuccess('Email digest schedule updated.');
    } catch (err) {
      setDigestSaveError(
        extractErrorMessage(err, 'Could not save your digest schedule right now.'),
      );
    } finally {
      setSavingDigest(false);
    }
  };

  const handleExportData = async () => {
    setExportError(null);
    setExportSuccess(null);
    setExporting(true);
    try {
      const blob = await downloadAccountExport();
      const url = URL.createObjectURL(blob);
      try {
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = 'internship-agent-export.json';
        document.body.appendChild(anchor);
        anchor.click();
        document.body.removeChild(anchor);
      } finally {
        URL.revokeObjectURL(url);
      }
      setExportSuccess(
        'Downloaded internship-agent-export.json (private API keys are never included).',
      );
    } catch (err) {
      setExportError(extractErrorMessage(err, 'Could not download your data export right now.'));
    } finally {
      setExporting(false);
    }
  };

  const openDeleteModal = () => {
    setConfirmText('');
    setDeleteError(null);
    setDeleteModalOpen(true);
  };

  const closeDeleteModal = () => {
    if (deleting) {
      return;
    }
    setDeleteModalOpen(false);
    setConfirmText('');
    setDeleteError(null);
  };

  const handleDeleteAccount = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (confirmText.trim() !== 'DELETE') {
      setDeleteError('Please type DELETE in all caps to confirm permanent deletion.');
      return;
    }

    setDeleteError(null);
    setDeleting(true);
    try {
      await deleteAccount('DELETE');
      await signOut();
      navigate('/login', { replace: true });
    } catch (err) {
      setDeleteError(extractErrorMessage(err, 'Could not delete your account right now.'));
      setDeleting(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <header className="space-y-1.5">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#e4efff] text-[#136299] text-[11.5px] font-bold">
          <Settings className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Account, Digests &amp; Privacy Controls</span>
        </div>
        <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">Account</h1>
        <p className="text-[13px] text-[#4a6080] leading-relaxed">
          Pause or resume automated scans, configure your email digest schedule, export a copy of
          your data, or permanently delete your account.
        </p>
      </header>

      <section
        aria-label="Agent status and pause controls"
        className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-[16px] font-bold text-[#0f1c2b]">Agent status</h2>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11.5px] font-bold border ${
                  isPaused
                    ? 'bg-[#fef3c7] border-[#e8a94a]/50 text-[#984623]'
                    : 'bg-[#8df5df]/40 border-[#006b5c]/30 text-[#005045]'
                }`}
              >
                {isPaused ? 'Paused' : 'Active'}
              </span>
            </div>
            <p className="text-[12.5px] text-[#4a6080]">
              Signed in as <strong className="text-[#0f1c2b]">{me?.email ?? 'Member'}</strong>
              {me?.name ? ` (${me.name})` : ''}
              {me?.role === 'admin' ? ' · Workspace Admin' : ''}.
            </p>
          </div>

          <button
            type="button"
            disabled={togglingPause}
            onClick={() => {
              void handleTogglePause();
            }}
            className={`${isPaused ? 'btn-primary' : 'btn-secondary'} disabled:opacity-50`}
          >
            {isPaused ? (
              <PlayCircle className="w-4 h-4" aria-hidden="true" />
            ) : (
              <PauseCircle className="w-4 h-4" aria-hidden="true" />
            )}
            {togglingPause
              ? isPaused
                ? 'Resuming...'
                : 'Pausing...'
              : isPaused
                ? 'Resume agent'
                : 'Pause agent'}
          </button>
        </div>

        <p className="text-[12.5px] text-[#41474f] bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-3.5 leading-relaxed">
          {isPaused
            ? 'Your agent is currently paused. New automated job matching and digest emails are skipped while your saved matches and tracker remain available.'
            : 'Your agent runs twice daily (9:00 AM and 9:00 PM IST) to discover new openings matching your profile and preferences.'}
        </p>

        {pauseError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{pauseError}</span>
          </div>
        )}

        {pauseMessage && (
          <div
            role="status"
            className="flex items-start gap-2.5 bg-[#8df5df]/35 border border-[#006b5c]/30 text-[#005045] rounded-xl p-3.5 text-[13px] font-medium"
          >
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-[#006b5c]" aria-hidden="true" />
            <span>{pauseMessage}</span>
          </div>
        )}
      </section>

      <section
        aria-label="Email digest schedule"
        className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-4"
      >
        <div className="flex items-center gap-2">
          <Mail className="w-4 h-4 text-[#136299]" aria-hidden="true" />
          <h2 className="text-[16px] font-bold text-[#0f1c2b]">Email digest schedule</h2>
        </div>

        {isPaused && (
          <div className="bg-[#fef3c7]/70 border border-[#e8a94a]/50 text-[#984623] rounded-xl p-3.5 text-[12.5px]">
            Digest emails are temporarily held while your agent is paused. Any changes here will
            take effect when you resume.
          </div>
        )}

        {loadingPrefs ? (
          <SkeletonCard variant="list" count={2} />
        ) : prefsError ? (
          <div
            role="alert"
            className="bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-[13px]"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-[#ba1a1a]" aria-hidden="true" />
              <span>{prefsError}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                void loadPreferences();
              }}
              className="btn-secondary text-[12px] py-1.5 px-3"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
              Retry
            </button>
          </div>
        ) : (
          <form onSubmit={(e) => void handleSaveDigest(e)} className="space-y-4">
            {digestSaveError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
              >
                <AlertCircle
                  className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]"
                  aria-hidden="true"
                />
                <span>{digestSaveError}</span>
              </div>
            )}

            {digestSuccess && (
              <div
                role="status"
                className="flex items-start gap-2.5 bg-[#8df5df]/35 border border-[#006b5c]/30 text-[#005045] rounded-xl p-3.5 text-[13px] font-medium"
              >
                <CheckCircle2
                  className="w-4 h-4 shrink-0 mt-0.5 text-[#006b5c]"
                  aria-hidden="true"
                />
                <span>{digestSuccess}</span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {DIGEST_MODE_OPTIONS.map((opt) => {
                const checked = digestMode === opt.value;
                return (
                  <label
                    key={opt.value}
                    className={`flex items-start gap-2.5 p-3.5 rounded-xl border cursor-pointer transition-colors ${
                      checked
                        ? 'bg-[#eef4ff] border-[#136299]'
                        : 'bg-[#f8f9ff] border-[#d4dde8] hover:border-[#5b9bd5]'
                    }`}
                  >
                    <input
                      type="radio"
                      name="account_digest_mode"
                      value={opt.value}
                      checked={checked}
                      disabled={savingDigest}
                      onChange={() => setDigestMode(opt.value)}
                      className="mt-0.5 accent-[#136299]"
                    />
                    <span className="space-y-0.5">
                      <span className="block text-[13px] font-bold text-[#0f1c2b]">
                        {opt.label}
                      </span>
                      <span className="block text-[12px] text-[#4a6080]">{opt.detail}</span>
                    </span>
                  </label>
                );
              })}
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={savingDigest}
                className="btn-primary disabled:opacity-50"
              >
                {savingDigest ? 'Saving...' : 'Save digest setting'}
              </button>
            </div>
          </form>
        )}
      </section>

      <section
        aria-label="Export account data"
        className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 sm:p-6 shadow-sm space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1 max-w-xl">
            <h2 className="text-[16px] font-bold text-[#0f1c2b]">Export your data</h2>
            <p className="text-[12.5px] text-[#4a6080] leading-relaxed">
              Download a JSON archive of your account details, profile, preferences, matched
              internships, notifications, and usage history. Private API keys are never exported
              or exposed in plain text.
            </p>
          </div>
          <button
            type="button"
            disabled={exporting}
            onClick={() => {
              void handleExportData();
            }}
            className="btn-secondary shrink-0 disabled:opacity-50"
          >
            <Download className="w-4 h-4" aria-hidden="true" />
            {exporting ? 'Preparing export...' : 'Export my data'}
          </button>
        </div>

        <div className="flex items-center gap-2 text-[12px] text-[#4a6080]">
          <ShieldCheck className="w-4 h-4 text-[#006b5c] shrink-0" aria-hidden="true" />
          <span>
            Review how your data is handled anytime in our{' '}
            <Link to="/privacy" className="font-semibold text-[#136299] hover:underline">
              Privacy Notice
            </Link>
            .
          </span>
        </div>

        {exportError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{exportError}</span>
          </div>
        )}

        {exportSuccess && (
          <div
            role="status"
            className="flex items-start gap-2.5 bg-[#8df5df]/35 border border-[#006b5c]/30 text-[#005045] rounded-xl p-3.5 text-[13px] font-medium"
          >
            <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-[#006b5c]" aria-hidden="true" />
            <span>{exportSuccess}</span>
          </div>
        )}
      </section>

      <section
        aria-label="Delete account"
        className="bg-[#ffffff] border border-[#ba1a1a]/35 rounded-2xl p-5 sm:p-6 shadow-sm space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1 max-w-xl">
            <div className="flex items-center gap-2 text-[#93000a]">
              <AlertTriangle className="w-4 h-4 text-[#ba1a1a] shrink-0" aria-hidden="true" />
              <h2 className="text-[16px] font-bold">Danger zone</h2>
            </div>
            <p className="text-[12.5px] text-[#41474f] leading-relaxed">
              Permanently delete your account, profile, preferences, saved job matches,
              notifications, and sign-in record. This action cannot be undone.
            </p>
          </div>
          <button
            type="button"
            onClick={openDeleteModal}
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-[#ba1a1a] hover:bg-[#93000a] text-[#ffffff] text-[13px] font-semibold transition-colors cursor-pointer shrink-0"
          >
            <Trash2 className="w-4 h-4" aria-hidden="true" />
            Delete my account and data
          </button>
        </div>
      </section>

      {deleteModalOpen && (
        <div
          className="modal-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              closeDeleteModal();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-account-modal-title"
            className="modal-card p-6 space-y-4"
          >
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="w-9 h-9 rounded-full bg-[#ffdad6] text-[#ba1a1a] flex items-center justify-center shrink-0">
                  <AlertTriangle className="w-5 h-5" aria-hidden="true" />
                </span>
                <div>
                  <h3
                    id="delete-account-modal-title"
                    className="text-[17px] font-bold text-[#0f1c2b]"
                  >
                    Delete your account permanently?
                  </h3>
                  <p className="text-[12px] text-[#4a6080]">This action cannot be reversed.</p>
                </div>
              </div>
              <button
                type="button"
                disabled={deleting}
                aria-label="Close confirmation dialog"
                onClick={closeDeleteModal}
                className="p-1.5 rounded-lg text-[#4a6080] hover:bg-[#e4efff] cursor-pointer disabled:opacity-50"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <p className="text-[13px] text-[#41474f] leading-relaxed">
              Deleting your account immediately removes your profile, preferences, job matches,
              application tracker history, notifications, and authentication record. Aggregate
              daily AI token counts are anonymized with your user ID removed.
            </p>

            {deleteError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3 text-[12.5px]"
              >
                <AlertCircle
                  className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]"
                  aria-hidden="true"
                />
                <span>{deleteError}</span>
              </div>
            )}

            <form onSubmit={(e) => void handleDeleteAccount(e)} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="delete-confirm-input"
                  className="block text-[12.5px] font-bold text-[#0f1c2b]"
                >
                  Type <span className="font-mono text-[#ba1a1a]">DELETE</span> to confirm
                </label>
                <input
                  id="delete-confirm-input"
                  type="text"
                  autoComplete="off"
                  disabled={deleting}
                  value={confirmText}
                  onChange={(e) => setConfirmText(e.target.value)}
                  placeholder="DELETE"
                  className="w-full px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] font-mono text-[#0f1c2b] focus:outline-none focus:border-[#ba1a1a] focus:bg-[#ffffff]"
                />
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2 border-t border-[#e4efff]">
                <button
                  type="button"
                  disabled={deleting}
                  onClick={closeDeleteModal}
                  className="btn-secondary disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={deleting || confirmText.trim() !== 'DELETE'}
                  className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-[#ba1a1a] hover:bg-[#93000a] text-[#ffffff] text-[13px] font-semibold transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <Trash2 className="w-4 h-4" aria-hidden="true" />
                  {deleting ? 'Deleting account...' : 'Confirm permanent deletion'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
