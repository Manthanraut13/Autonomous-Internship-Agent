import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  Activity,
  Bell,
  Briefcase,
  ChevronDown,
  Clock,
  Columns3,
  Globe,
  LogOut,
  Menu,
  MoreHorizontal,
  PauseCircle,
  Settings,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { getNotifications } from '../lib/api';
import { getNextIstRunInfo, type NextIstRunInfo } from '../lib/schedule';
import { NotificationDrawer } from './NotificationDrawer';

export interface LayoutProps {
  children?: ReactNode;
  quotaSummary?: string;
}

export function Layout({ children, quotaSummary }: LayoutProps) {
  const { me, signOut } = useAuth();
  const location = useLocation();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [istRun, setIstRun] = useState<NextIstRunInfo>(() => getNextIstRunInfo());

  const userMenuRef = useRef<HTMLDivElement | null>(null);
  const isPaused = me?.status === 'paused';
  const isAdmin = me?.role === 'admin';

  // Update IST run countdown every minute
  useEffect(() => {
    const timer = window.setInterval(() => {
      setIstRun(getNextIstRunInfo());
    }, 60_000);
    return () => {
      window.clearInterval(timer);
    };
  }, []);

  // Fetch initial unread notification count safely
  useEffect(() => {
    if (!me || me.status === 'pending' || me.status === 'banned') {
      return;
    }
    let active = true;
    void getNotifications({ limit: 1, offset: 0 })
      .then((res) => {
        if (active && res && typeof res.unread_count === 'number') {
          setUnreadCount(res.unread_count);
        }
      })
      .catch(() => undefined);

    return () => {
      active = false;
    };
  }, [me]);

  // Close menus on route navigation
  useEffect(() => {
    setMobileNavOpen(false);
    setUserMenuOpen(false);
  }, [location.pathname]);

  // Close user menu on Escape or outside click
  useEffect(() => {
    if (!userMenuOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setUserMenuOpen(false);
      }
    };
    const handleMouseDown = (event: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    document.addEventListener('mousedown', handleMouseDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.removeEventListener('mousedown', handleMouseDown);
    };
  }, [userMenuOpen]);

  const userInitial = (me?.name?.[0] || me?.email?.[0] || 'U').toUpperCase();
  const displayName = me?.name || me?.email || 'Member';

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `sidebar-link ${isActive ? 'active' : ''}`.trim();

  const bottomLinkClass = ({ isActive }: { isActive: boolean }) =>
    `mobile-bottom-link ${isActive ? 'active' : ''}`.trim();

  return (
    <div className="app-container">
      {mobileNavOpen && (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      <aside
        aria-label="Primary navigation"
        className={`sidebar ${mobileNavOpen ? 'mobile-open' : ''}`.trim()}
      >
        <div className="sidebar-brand justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-[#136299] text-white flex items-center justify-center font-bold text-sm shrink-0">
              IA
            </div>
            <span className="sidebar-label font-bold text-[14px] text-[#0f1c2b] tracking-tight">
              Internship Agent
            </span>
          </div>
          {mobileNavOpen && (
            <button
              type="button"
              aria-label="Close navigation menu"
              onClick={() => setMobileNavOpen(false)}
              className="p-1 rounded-md text-[#4a6080] hover:bg-[#e4efff] sm:hidden cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          )}
        </div>

        <nav className="sidebar-nav">
          <NavLink to="/matches" className={navLinkClass}>
            <Briefcase className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Matches</span>
          </NavLink>
          <NavLink to="/tracker" className={navLinkClass}>
            <Columns3 className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Tracker</span>
          </NavLink>
          <NavLink to="/preferences" className={navLinkClass}>
            <SlidersHorizontal className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Preferences</span>
          </NavLink>
          <NavLink to="/profile" className={navLinkClass}>
            <UserCheck className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Profile</span>
          </NavLink>
          <NavLink to="/account" className={navLinkClass}>
            <Settings className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Account</span>
          </NavLink>

          <div className="sidebar-section-label">Coming Soon</div>
          <NavLink to="/sources" className={navLinkClass}>
            <Globe className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Sources</span>
            <span className="sidebar-badge">Soon</span>
          </NavLink>
          <NavLink to="/usage" className={navLinkClass}>
            <Activity className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
            <span className="sidebar-label">Usage &amp; Quota</span>
            <span className="sidebar-badge">Soon</span>
          </NavLink>
          {isAdmin && (
            <NavLink to="/admin" className={navLinkClass}>
              <ShieldAlert className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
              <span className="sidebar-label">Admin</span>
              <span className="sidebar-badge">Soon</span>
            </NavLink>
          )}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-status-card">
            {isPaused ? (
              <div className="space-y-1">
                <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#fef3c7] text-[#b45309] text-[12px] font-bold">
                  <span className="w-2 h-2 rounded-full bg-[#e8a94a]" aria-hidden="true" />
                  Agent Paused
                </div>
                <p className="text-[11px] text-[#4a6080]">Digests &amp; new matches paused</p>
              </div>
            ) : (
              <div className="space-y-1">
                <div className="inline-flex items-center justify-center gap-2 text-[12px] font-bold text-[#006b5c]">
                  <span className="pulse-dot" aria-hidden="true" />
                  Agent Active
                </div>
                <p className="text-[11px] text-[#4a6080]">Runs at 9:00 AM &amp; 9:00 PM IST</p>
              </div>
            )}
          </div>

          <div className="sidebar-footer-links">
            <NavLink to="/privacy" className={navLinkClass}>
              <ShieldCheck className="w-4 h-4 shrink-0 mr-2.5" aria-hidden="true" />
              <span className="sidebar-label">Privacy Notice</span>
            </NavLink>
          </div>
        </div>
      </aside>

      <div className="main-wrapper">
        <header className="top-header">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              className="mobile-menu-btn"
              aria-label="Open navigation menu"
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen(true)}
            >
              <Menu className="w-4 h-4" aria-hidden="true" />
            </button>
            <span className="font-bold text-[14px] text-[#0f1c2b] sm:hidden truncate">
              Internship Agent
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            {isPaused ? (
              <span className="header-pill bg-[#fef3c7] border-[#e8a94a]/50 text-[#984623]">
                <PauseCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Agent paused</span>
              </span>
            ) : (
              <span
                className="header-pill"
                title={`Next scheduled scan at ${istRun.nextLabel}`}
              >
                <Clock className="w-3.5 h-3.5 text-[#136299] shrink-0" aria-hidden="true" />
                <span>
                  Next run: <span className="font-mono text-[#0f1c2b]">{istRun.countdown}</span>
                </span>
                <span className="hidden md:inline text-[#7a95b0]">({istRun.nextLabel})</span>
              </span>
            )}

            <Link
              to="/usage"
              title="Daily AI review quota resets at 12:00 AM IST"
              className="header-pill hidden sm:inline-flex hover:bg-[#dce9fe] transition-colors"
            >
              <Sparkles className="w-3.5 h-3.5 text-[#006b5c] shrink-0" aria-hidden="true" />
              <span>{quotaSummary ?? 'AI Review: Dynamic daily quota'}</span>
            </Link>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label={
                unreadCount > 0 ? `Notifications (${unreadCount} unread)` : 'Notifications'
              }
              className="relative inline-flex items-center justify-center w-9 h-9 rounded-lg border border-[#d4dde8] bg-[#ffffff] text-[#41474f] hover:bg-[#e4efff] hover:text-[#136299] transition-colors cursor-pointer"
            >
              <Bell className="w-4 h-4" aria-hidden="true" />
              {unreadCount > 0 && (
                <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#984623] text-white text-[10px] font-bold flex items-center justify-center">
                  {unreadCount > 99 ? '99+' : unreadCount}
                </span>
              )}
            </button>

            <div className="relative" ref={userMenuRef}>
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={userMenuOpen}
                onClick={() => setUserMenuOpen((prev) => !prev)}
                className="inline-flex items-center gap-2 px-2 py-1 rounded-lg border border-[#d4dde8] bg-[#ffffff] hover:bg-[#eef4ff] transition-colors cursor-pointer"
              >
                <span className="w-7 h-7 rounded-full bg-[#136299] text-white text-[12px] font-bold flex items-center justify-center shrink-0">
                  {userInitial}
                </span>
                <span className="hidden md:inline text-[12.5px] font-semibold text-[#0f1c2b] max-w-[140px] truncate">
                  {displayName}
                </span>
                {isPaused && (
                  <span className="hidden sm:inline-flex px-1.5 py-0.5 rounded bg-[#fef3c7] border border-[#e8a94a]/40 text-[#984623] text-[10px] font-bold">
                    Paused
                  </span>
                )}
                <ChevronDown className="w-3.5 h-3.5 text-[#7a95b0]" aria-hidden="true" />
              </button>

              {userMenuOpen && (
                <div role="menu" className="user-menu-dropdown">
                  <div className="px-2.5 py-2 border-b border-[#e4efff] mb-1">
                    <p className="text-[13px] font-bold text-[#0f1c2b] truncate">
                      {me?.name || 'Member'}
                    </p>
                    <p className="text-[11px] text-[#4a6080] truncate">{me?.email || ''}</p>
                    <span
                      className={`inline-block mt-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        isPaused
                          ? 'bg-[#fef3c7] text-[#984623]'
                          : 'bg-[#8df5df]/50 text-[#006b5c]'
                      }`}
                    >
                      {isPaused ? 'Paused' : 'Active'}
                    </span>
                  </div>
                  <Link to="/account" role="menuitem" className="user-menu-item">
                    <Settings className="w-4 h-4 text-[#4a6080]" aria-hidden="true" />
                    Account &amp; Data
                  </Link>
                  <Link to="/privacy" role="menuitem" className="user-menu-item">
                    <ShieldCheck className="w-4 h-4 text-[#4a6080]" aria-hidden="true" />
                    Privacy Notice
                  </Link>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      void signOut();
                    }}
                    className="user-menu-item text-[#ba1a1a]"
                  >
                    <LogOut className="w-4 h-4" aria-hidden="true" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="content-area">{children ?? <Outlet />}</main>
      </div>

      <nav aria-label="Mobile navigation" className="mobile-bottom-nav">
        <NavLink to="/matches" className={bottomLinkClass}>
          <Briefcase className="w-4 h-4" aria-hidden="true" />
          <span>Matches</span>
        </NavLink>
        <NavLink to="/tracker" className={bottomLinkClass}>
          <Columns3 className="w-4 h-4" aria-hidden="true" />
          <span>Tracker</span>
        </NavLink>
        <NavLink to="/preferences" className={bottomLinkClass}>
          <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
          <span>Prefs</span>
        </NavLink>
        <NavLink to="/account" className={bottomLinkClass}>
          <Settings className="w-4 h-4" aria-hidden="true" />
          <span>Account</span>
        </NavLink>
        <button
          type="button"
          className="mobile-bottom-link"
          aria-label="Open full navigation menu"
          onClick={() => setMobileNavOpen(true)}
        >
          <MoreHorizontal className="w-4 h-4" aria-hidden="true" />
          <span>More</span>
        </button>
      </nav>

      <NotificationDrawer
        isOpen={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        onUnreadCountChange={setUnreadCount}
      />
    </div>
  );
}
