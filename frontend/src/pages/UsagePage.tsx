import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  KeyRound,
  RefreshCw,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { SkeletonCard } from '../components/SkeletonCard';
import { ApiError, deleteGroqKey, getUsage, saveGroqKey } from '../lib/api';
import type { UsageResponse } from '../types/api';

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function UsagePage() {
  const [usage, setUsage] = useState<UsageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [apiKeyInput, setApiKeyInput] = useState('');
  const [savingKey, setSavingKey] = useState(false);
  const [removingKey, setRemovingKey] = useState(false);

  const loadUsage = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getUsage();
      setUsage(data);
    } catch (err) {
      setError(getErrorMessage(err, 'Could not load your AI review quota right now.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUsage();
  }, [loadUsage]);

  const handleSaveKey = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = apiKeyInput.trim();
    if (!cleaned || savingKey) return;
    setSavingKey(true);
    setError(null);
    setFeedback(null);
    try {
      await saveGroqKey(cleaned);
      setApiKeyInput('');
      setFeedback('Your Groq API key was verified, encrypted, and saved.');
      await loadUsage();
    } catch (err) {
      setError(getErrorMessage(err, 'Could not save your Groq API key.'));
    } finally {
      setSavingKey(false);
    }
  };

  const handleRemoveKey = async () => {
    if (removingKey) return;
    setRemovingKey(true);
    setError(null);
    setFeedback(null);
    try {
      await deleteGroqKey();
      setFeedback('Your personal Groq API key was removed. Using shared daily quota.');
      await loadUsage();
    } catch (err) {
      setError(getErrorMessage(err, 'Could not remove your Groq API key.'));
    } finally {
      setRemovingKey(false);
    }
  };

  const pct =
    usage && usage.daily_quota > 0
      ? Math.min(100, Math.round((usage.reviews_used_today / usage.daily_quota) * 100))
      : 0;

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">Usage &amp; Quota</h1>
        <p className="text-[13px] text-[#4a6080]">
          Quick Match scoring runs on every listing for free. AI Review adds deeper reasoning for
          your top matches within your daily allowance.
        </p>
      </header>

      {error && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => void loadUsage()}
            className="text-[12px] font-semibold underline shrink-0 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {feedback && (
        <div
          role="status"
          className="flex items-center gap-2 bg-[#e6f7f4] border border-[#b7e4dc] text-[#006b5c] rounded-xl p-3 text-[13px]"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{feedback}</span>
        </div>
      )}

      {loading || !usage ? (
        <SkeletonCard variant="panel" count={2} />
      ) : (
        <>
          <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-[#136299]" aria-hidden="true" />
                <h2 className="text-[16px] font-bold text-[#0f1c2b]">Daily AI Reviews</h2>
              </div>
              <button
                type="button"
                onClick={() => void loadUsage()}
                className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[#136299] hover:underline cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                Refresh
              </button>
            </div>

            <div className="space-y-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-[15px] font-bold text-[#0f1c2b]">
                  AI reviews today: {usage.reviews_used_today} of {usage.daily_quota}, resets at{' '}
                  {usage.reset_label}
                </p>
                <span
                  className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                    usage.has_byo_key
                      ? 'bg-[#e6f7f4] text-[#006b5c] border-[#b7e4dc]'
                      : 'bg-[#eef4ff] text-[#136299] border-[#c5d7ee]'
                  }`}
                >
                  {usage.has_byo_key ? 'Using your own key' : 'Shared beta pool'}
                </span>
              </div>
              <div
                role="progressbar"
                aria-valuenow={usage.reviews_used_today}
                aria-valuemin={0}
                aria-valuemax={Math.max(1, usage.daily_quota)}
                className="w-full h-2.5 rounded-full bg-[#e4efff] overflow-hidden"
              >
                <div
                  className="h-full bg-[#136299] transition-all duration-300"
                  style={{ width: `${pct}%` }}
                />
              </div>
              {usage.shared_budget_exhausted && !usage.has_byo_key && (
                <p className="text-[12.5px] text-[#9a5b13]">
                  The shared daily AI review pool has reached its reserve limit for today. New
                  matches still receive Quick Match scores automatically, or you can add your own
                  free Groq key below.
                </p>
              )}
            </div>
          </section>

          <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-5 shadow-sm space-y-4">
            <div className="flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-[#136299]" aria-hidden="true" />
              <h2 className="text-[16px] font-bold text-[#0f1c2b]">Add my own Groq API key</h2>
            </div>

            {usage.has_byo_key ? (
              <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-[#e6f7f4]/60 border border-[#b7e4dc]">
                <div className="space-y-0.5">
                  <div className="text-[13.5px] font-bold text-[#0f1c2b]">
                    Personal key active (ending in ••••{usage.byo_key_last4})
                  </div>
                  <div className="text-[12px] text-[#4a6080]">
                    Your key is encrypted at rest and never shown again. You get up to{' '}
                    {usage.daily_quota} AI reviews per day independent of the shared pool.
                  </div>
                </div>
                <button
                  type="button"
                  disabled={removingKey}
                  onClick={() => void handleRemoveKey()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[12px] font-semibold border border-[#ba1a1a]/40 text-[#93000a] bg-[#ffffff] hover:bg-[#ffdad6]/40 cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  {removingKey ? 'Removing...' : 'Remove key'}
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                <ol className="list-decimal list-inside space-y-1.5 text-[12.5px] text-[#4a6080] bg-[#f8f9ff] border border-[#d4dde8] rounded-xl p-3.5">
                  <li>
                    Sign in to{' '}
                    <a
                      href="https://console.groq.com/keys"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[#136299] font-semibold hover:underline"
                    >
                      Groq Console → API Keys
                      <ExternalLink className="w-3 h-3" aria-hidden="true" />
                    </a>{' '}
                    (free tier available).
                  </li>
                  <li>Click Create API Key and copy the key starting with gsk_.</li>
                  <li>Paste it below — we verify it once, encrypt it, and never display it again.</li>
                </ol>

                <form onSubmit={handleSaveKey} className="flex flex-col sm:flex-row gap-2.5">
                  <input
                    type="password"
                    value={apiKeyInput}
                    onChange={(e) => setApiKeyInput(e.target.value)}
                    placeholder="gsk_..."
                    aria-label="Groq API key"
                    autoComplete="off"
                    className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] font-mono focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
                  />
                  <button
                    type="submit"
                    disabled={savingKey || !apiKeyInput.trim()}
                    className="btn-primary"
                  >
                    {savingKey ? 'Verifying...' : 'Verify & save key'}
                  </button>
                </form>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
