import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

export interface ProtectedRouteProps {
  requireOnboardingComplete?: boolean;
  children?: ReactNode;
}

export function ProtectedRoute({
  requireOnboardingComplete = true,
  children,
}: ProtectedRouteProps) {
  const { session, me, loading, error, signOut, refreshMe } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div
        role="status"
        aria-busy="true"
        className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4"
      >
        <div className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl px-8 py-6 text-center shadow-sm">
          <div className="w-7 h-7 mx-auto mb-3 rounded-full border-2 border-[#136299] border-t-transparent animate-spin" />
          <p className="text-[13px] font-medium text-[#4a6080]">Checking your account...</p>
        </div>
      </div>
    );
  }

  if (session && !me && error) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4">
        <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 text-center shadow-sm">
          <h1 className="text-lg font-bold text-[#0f1c2b] mb-2">Connection Issue</h1>
          <p className="text-[13px] text-[#4a6080] mb-5">{error}</p>
          <div className="flex items-center justify-center gap-3">
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                void refreshMe();
              }}
            >
              Try again
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                void signOut();
              }}
            >
              Sign out
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!session || !me) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (me.status === 'banned') {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4">
        <div className="max-w-md w-full bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 text-center shadow-sm">
          <div className="inline-flex items-center justify-center w-11 h-11 rounded-full bg-[#ffdad6] text-[#ba1a1a] font-bold text-lg mb-3">
            !
          </div>
          <h1 className="text-lg font-bold text-[#0f1c2b] mb-2">Account Suspended</h1>
          <p className="text-[13px] text-[#4a6080] mb-5">
            This account has been suspended and cannot access the dashboard. If you believe
            this is a mistake, contact your workspace administrator.
          </p>
          <button
            type="button"
            className="btn-secondary w-full"
            onClick={() => {
              void signOut();
            }}
          >
            Sign out
          </button>
        </div>
      </div>
    );
  }

  if (me.status === 'pending') {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requireOnboardingComplete && me.onboarding_step < 8 && location.pathname !== '/onboarding') {
    return <Navigate to="/onboarding" replace />;
  }

  return <>{children ?? <Outlet />}</>;
}
