import { useRef, useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  KeyRound,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { ApiError, redeemInvite } from '../lib/api';

interface LocationState {
  from?: {
    pathname?: string;
  };
}

function mapInviteError(err: unknown): string {
  if (err instanceof ApiError) {
    const lower = err.message.toLowerCase();
    if (err.status === 429) {
      return 'Too many failed invite attempts. Please wait 15 minutes and try again.';
    }
    if (err.status === 403) {
      return 'This account has been suspended and cannot redeem an invite.';
    }
    if (lower.includes('blank')) {
      return 'Please enter your invite code.';
    }
    if (lower.includes('revoked')) {
      return 'This invite code has been revoked. Ask your workspace organizer for a new code.';
    }
    if (lower.includes('expired')) {
      return 'This invite code has expired. Ask your workspace organizer for a fresh code.';
    }
    if (lower.includes('maximum') || lower.includes('used') || lower.includes('exhausted')) {
      return 'This invite code has already reached its usage limit. Request a new code from your organizer.';
    }
    if (lower.includes('invalid')) {
      return 'That invite code is invalid. Double-check for typos and try again.';
    }
    return err.message || 'Could not verify that invite code. Please try again.';
  }
  return 'We could not verify your invite code right now. Check your connection and try again.';
}

export function LoginPage() {
  const {
    session,
    me,
    loading,
    error: authError,
    isConfigured,
    signInWithGoogle,
    signOut,
    refreshMe,
  } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const submittingInviteRef = useRef(false);
  const oauthLoadingRef = useRef(false);
  const [inviteCode, setInviteCode] = useState('');
  const [submittingInvite, setSubmittingInvite] = useState(false);
  const [oauthLoading, setOauthLoading] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const fromPath = (location.state as LocationState | null)?.from?.pathname;

  if (loading) {
    return (
      <div
        role="status"
        aria-busy="true"
        className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4"
      >
        <div className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl px-8 py-6 text-center shadow-sm">
          <div className="w-7 h-7 mx-auto mb-3 rounded-full border-2 border-[#136299] border-t-transparent animate-spin" />
          <p className="text-[13px] font-medium text-[#4a6080]">Checking your session...</p>
        </div>
      </div>
    );
  }

  if (session && !me && authError) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4">
        <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 text-center shadow-sm space-y-4">
          <div className="inline-flex items-center justify-center w-11 h-11 rounded-full bg-[#ffdad6] text-[#ba1a1a]">
            <AlertCircle className="w-5 h-5" aria-hidden="true" />
          </div>
          <h1 className="text-[20px] font-bold text-[#0f1c2b]">Connection Issue</h1>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">{authError}</p>
          <div className="flex items-center justify-center gap-3 pt-1">
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                void refreshMe();
              }}
            >
              <RefreshCw className="w-4 h-4" aria-hidden="true" />
              Try again
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                void signOut();
              }}
            >
              <LogOut className="w-4 h-4" aria-hidden="true" />
              Sign out
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (session && me && me.status === 'banned') {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4">
        <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 text-center shadow-sm space-y-4">
          <div className="inline-flex items-center justify-center w-11 h-11 rounded-full bg-[#ffdad6] text-[#ba1a1a] font-bold text-lg">
            !
          </div>
          <h1 className="text-[20px] font-bold text-[#0f1c2b]">Account Suspended</h1>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">
            This account has been suspended and cannot access Autonomous Internship Agent. If you
            believe this is a mistake, contact your workspace administrator.
          </p>
          <button
            type="button"
            className="btn-secondary w-full"
            onClick={() => {
              void signOut();
            }}
          >
            <LogOut className="w-4 h-4" aria-hidden="true" />
            Sign out
          </button>
        </div>
      </div>
    );
  }

  if (session && me && (me.status === 'active' || me.status === 'paused')) {
    const destination =
      me.onboarding_step < 8
        ? '/onboarding'
        : fromPath && fromPath !== '/login'
          ? fromPath
          : '/matches';
    return <Navigate to={destination} replace />;
  }

  const handleGoogleSignIn = async () => {
    if (oauthLoading || oauthLoadingRef.current) {
      return;
    }
    oauthLoadingRef.current = true;
    setFormError(null);
    setOauthLoading(true);
    try {
      await signInWithGoogle();
    } catch (err) {
      setFormError(
        err instanceof Error && err.message
          ? err.message
          : 'Unable to start Google sign-in. Please try again.',
      );
      oauthLoadingRef.current = false;
      setOauthLoading(false);
    }
  };

  const handleInviteSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submittingInvite || submittingInviteRef.current) {
      return;
    }
    const trimmed = inviteCode.trim();
    if (!trimmed) {
      setFormError('Please enter your invite code.');
      return;
    }

    submittingInviteRef.current = true;
    setFormError(null);
    setSubmittingInvite(true);
    try {
      await redeemInvite(trimmed);
      const updatedMe = await refreshMe();
      if (!updatedMe) {
        return;
      }
      const target =
        updatedMe.onboarding_step < 8
          ? '/onboarding'
          : fromPath && fromPath !== '/login'
            ? fromPath
            : '/matches';
      navigate(target, { replace: true });
    } catch (err) {
      setFormError(mapInviteError(err));
    } finally {
      submittingInviteRef.current = false;
      setSubmittingInvite(false);
    }
  };

  if (session && me && me.status === 'pending') {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4 py-10 text-[#0f1c2b]">
        <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 shadow-sm space-y-6">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#136299] text-[#ffffff] flex items-center justify-center font-bold text-[15px] tracking-tight shrink-0">
              IA
            </div>
            <div>
              <p className="text-[12px] font-bold uppercase tracking-wider text-[#136299]">
                Private Beta Access
              </p>
              <h1 className="text-[20px] font-bold text-[#0f1c2b] leading-tight">
                Enter your invite code
              </h1>
            </div>
          </div>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-3.5 text-[13px] text-[#41474f] space-y-1">
            <p>
              Signed in as <strong className="text-[#0f1c2b]">{me.email}</strong>
            </p>
            <p className="text-[12px] text-[#4a6080]">
              Enter the beta invite code from your organizer to unlock your internship agent.
            </p>
          </div>

          {formError && (
            <div
              role="alert"
              className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
              <span>{formError}</span>
            </div>
          )}

          <form onSubmit={handleInviteSubmit} noValidate className="space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="invite-code" className="block text-[13px] font-bold text-[#0f1c2b]">
                Invite code
              </label>
              <div className="relative">
                <KeyRound
                  className="w-4 h-4 text-[#7a95b0] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <input
                  id="invite-code"
                  type="text"
                  value={inviteCode}
                  maxLength={64}
                  autoComplete="off"
                  placeholder="e.g. BETA-2026"
                  disabled={submittingInvite}
                  onChange={(e) => {
                    setInviteCode(e.target.value);
                    if (formError) {
                      setFormError(null);
                    }
                  }}
                  className="w-full pl-9 pr-3 py-2.5 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] font-mono text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submittingInvite}
              className="btn-primary w-full disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {submittingInvite ? 'Checking invite...' : 'Activate account'}
            </button>
          </form>

          <div className="pt-3 border-t border-[#e4efff] flex flex-col gap-3">
            <button
              type="button"
              disabled={submittingInvite}
              onClick={() => {
                void signOut();
              }}
              className="btn-secondary w-full"
            >
              <LogOut className="w-4 h-4" aria-hidden="true" />
              Use a different Google account
            </button>

            <div className="text-center">
              <Link
                to="/privacy"
                className="text-[12px] font-semibold text-[#136299] hover:underline"
              >
                Privacy &amp; Data Notice
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4 py-10 text-[#0f1c2b]">
      <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 shadow-sm space-y-6">
        <header className="space-y-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#136299] text-[#ffffff] flex items-center justify-center font-bold text-[15px] tracking-tight shrink-0">
              IA
            </div>
            <div>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#e4efff] text-[#136299] text-[11px] font-bold">
                <Sparkles className="w-3 h-3" aria-hidden="true" />
                Invite-Only Beta
              </span>
            </div>
          </div>

          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight leading-snug">
            Sign in to Autonomous Internship Agent
          </h1>
          <p className="text-[13px] text-[#4a6080] leading-relaxed">
            Sign in with Google to receive twice-daily internship matches tailored to your resume,
            target roles, and preferred companies.
          </p>
        </header>

        {!isConfigured && (
          <div
            role="alert"
            className="flex items-start gap-2.5 bg-[#fef3c7] border border-[#e8a94a]/50 text-[#984623] rounded-xl p-3.5 text-[13px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              Google sign-in is not configured in this environment. Add your Supabase environment
              settings to sign in.
            </span>
          </div>
        )}

        {formError && (
          <div
            role="alert"
            className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
          >
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]" aria-hidden="true" />
            <span>{formError}</span>
          </div>
        )}

        <div className="space-y-3">
          <button
            type="button"
            disabled={!isConfigured || oauthLoading}
            onClick={() => {
              void handleGoogleSignIn();
            }}
            className="btn-primary w-full py-2.5 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {oauthLoading ? 'Redirecting to Google...' : 'Continue with Google'}
          </button>

          <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-3.5 flex items-start gap-2.5 text-[12px] text-[#41474f]">
            <ShieldCheck className="w-4 h-4 text-[#006b5c] shrink-0 mt-0.5" aria-hidden="true" />
            <span>
              New accounts require a beta invite code after Google sign-in. Your resume PDF is
              always deleted right after parsing.
            </span>
          </div>
        </div>

        <footer className="pt-3 border-t border-[#e4efff] text-center">
          <Link
            to="/privacy"
            className="text-[12px] font-semibold text-[#136299] hover:underline"
          >
            Privacy &amp; Data Notice
          </Link>
        </footer>
      </div>
    </div>
  );
}
