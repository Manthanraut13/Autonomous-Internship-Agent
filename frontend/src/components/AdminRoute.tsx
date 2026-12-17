import type { ReactNode } from 'react';
import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

export interface AdminRouteProps {
  children?: ReactNode;
}

export function AdminRoute({ children }: AdminRouteProps) {
  const { session, me, loading } = useAuth();

  if (loading) {
    return (
      <div
        role="status"
        aria-busy="true"
        className="min-h-screen flex items-center justify-center bg-[#eef2f7] px-4"
      >
        <div className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl px-8 py-6 text-center shadow-sm">
          <div className="w-7 h-7 mx-auto mb-3 rounded-full border-2 border-[#136299] border-t-transparent animate-spin" />
          <p className="text-[13px] font-medium text-[#4a6080]">Verifying permissions...</p>
        </div>
      </div>
    );
  }

  if (!session || !me) {
    return <Navigate to="/login" replace />;
  }

  if (me.role !== 'admin') {
    return <Navigate to="/matches" replace />;
  }

  return <>{children ?? <Outlet />}</>;
}
