import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bell, CheckCheck, X } from 'lucide-react';
import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../lib/api';
import type { NotificationItem } from '../types/api';
import { SkeletonCard } from './SkeletonCard';

export interface NotificationDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onUnreadCountChange?: (count: number) => void;
}

interface NotificationDisplay {
  title: string;
  body: string;
  targetPath: string | null;
}

function formatNotificationDisplay(item: NotificationItem): NotificationDisplay {
  const payload = item.payload ?? {};

  if (item.type === 'digest') {
    const rawCount = payload.match_count;
    const matchCount = typeof rawCount === 'number' ? rawCount : 0;
    const matchIds = Array.isArray(payload.match_ids)
      ? payload.match_ids.filter((id): id is string => typeof id === 'string')
      : [];

    const title =
      matchCount > 0
        ? `${matchCount} new internship ${matchCount === 1 ? 'match' : 'matches'} ready`
        : 'New match digest';
    const body =
      matchIds.length > 0
        ? 'Tap to review your top matched roles from the latest scheduled run.'
        : 'Open your Matches inbox to inspect your latest matches.';

    const targetPath =
      matchIds.length > 0
        ? `/matches/${matchIds[0]}?ref=digest&nid=${encodeURIComponent(item.id)}`
        : '/matches';

    return { title, body, targetPath };
  }

  const title =
    typeof payload.title === 'string' && payload.title.trim()
      ? payload.title
      : 'Agent notification';
  const body =
    typeof payload.message === 'string' && payload.message.trim()
      ? payload.message
      : 'Tap to view update details.';

  let targetPath: string | null = null;
  if (typeof payload.link === 'string' && payload.link.startsWith('/')) {
    targetPath = payload.link;
  } else if (typeof payload.match_id === 'string' && payload.match_id.trim()) {
    targetPath = `/matches/${payload.match_id}`;
  }

  return { title, body, targetPath };
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return '';
  }
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export function NotificationDrawer({
  isOpen,
  onClose,
  onUnreadCountChange,
}: NotificationDrawerProps) {
  const navigate = useNavigate();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [markingAll, setMarkingAll] = useState<boolean>(false);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await getNotifications({ limit: 30, offset: 0 });
      setItems(res.items);
      setUnreadCount(res.unread_count);
      onUnreadCountChange?.(res.unread_count);
    } catch {
      setError("Couldn't load notifications right now.");
    } finally {
      setLoading(false);
    }
  }, [onUnreadCountChange]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    void loadNotifications();
  }, [isOpen, loadNotifications]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) {
    return null;
  }

  const handleItemClick = async (item: NotificationItem) => {
    const display = formatNotificationDisplay(item);

    if (item.read_at === null) {
      const optimisticNow = new Date().toISOString();
      const nextUnread = Math.max(0, unreadCount - 1);
      setItems((prev) =>
        prev.map((entry) =>
          entry.id === item.id ? { ...entry, read_at: optimisticNow } : entry,
        ),
      );
      setUnreadCount(nextUnread);
      onUnreadCountChange?.(nextUnread);

      try {
        const res = await markNotificationRead(item.id);
        setItems((prev) =>
          prev.map((entry) =>
            entry.id === item.id ? { ...entry, read_at: res.read_at } : entry,
          ),
        );
      } catch {
        // Re-sync silently if mark-read failed
        void loadNotifications();
      }
    }

    if (display.targetPath) {
      onClose();
      navigate(display.targetPath);
    }
  };

  const handleMarkAllRead = async () => {
    if (markingAll || unreadCount === 0) {
      return;
    }
    setMarkingAll(true);
    try {
      await markAllNotificationsRead();
      const nowIso = new Date().toISOString();
      setItems((prev) =>
        prev.map((entry) => (entry.read_at ? entry : { ...entry, read_at: nowIso })),
      );
      setUnreadCount(0);
      onUnreadCountChange?.(0);
    } catch {
      setError("Couldn't update notifications right now.");
    } finally {
      setMarkingAll(false);
    }
  };

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onClick={onClose}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Notifications"
        className="drawer-panel"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-[#d4dde8] bg-[#f4f7fb]">
          <div className="flex items-center gap-2.5">
            <Bell className="w-4 h-4 text-[#136299]" aria-hidden="true" />
            <h2 className="text-[15px] font-bold text-[#0f1c2b]">Notifications</h2>
            {unreadCount > 0 && (
              <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-[#984623] text-white">
                {unreadCount} unread
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {unreadCount > 0 && (
              <button
                type="button"
                disabled={markingAll}
                onClick={() => {
                  void handleMarkAllRead();
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 text-[12px] font-semibold text-[#136299] hover:bg-[#e4efff] rounded-md transition-colors disabled:opacity-50 cursor-pointer"
              >
                <CheckCheck className="w-3.5 h-3.5" aria-hidden="true" />
                Mark all read
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close notifications"
              className="p-1.5 rounded-md text-[#4a6080] hover:bg-[#e4efff] hover:text-[#0f1c2b] transition-colors cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {loading && <SkeletonCard variant="list" count={4} />}

          {!loading && error && (
            <div className="bg-[#ffdad6]/50 border border-[#ba1a1a]/30 rounded-xl p-4 text-center space-y-3">
              <p className="text-[13px] font-medium text-[#93000a]">{error}</p>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  void loadNotifications();
                }}
              >
                Retry
              </button>
            </div>
          )}

          {!loading && !error && items.length === 0 && (
            <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-6 text-center space-y-2 mt-6">
              <div className="w-10 h-10 mx-auto rounded-full bg-[#e4efff] flex items-center justify-center text-[#136299]">
                <Bell className="w-5 h-5" aria-hidden="true" />
              </div>
              <h3 className="text-[14px] font-bold text-[#0f1c2b]">You&apos;re all caught up</h3>
              <p className="text-[12.5px] text-[#4a6080] leading-relaxed">
                When the 9:00 AM or 9:00 PM IST run finds matches for you, your digest
                notifications will appear here.
              </p>
            </div>
          )}

          {!loading && !error && items.length > 0 && (
            <ul className="space-y-2.5">
              {items.map((item) => {
                const isUnread = item.read_at === null;
                const display = formatNotificationDisplay(item);
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => {
                        void handleItemClick(item);
                      }}
                      className={`w-full text-left p-3.5 rounded-xl border transition-colors cursor-pointer flex items-start gap-3 ${
                        isUnread
                          ? 'bg-[#eef4ff] border-[#5b9bd5]/60 hover:bg-[#e4efff]'
                          : 'bg-[#ffffff] border-[#d4dde8] hover:bg-[#f4f7fb]'
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className={`w-2 h-2 rounded-full mt-1.5 shrink-0 ${
                          isUnread ? 'bg-[#984623]' : 'bg-[#c1c7d1]'
                        }`}
                      />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between gap-2 mb-0.5">
                          <span className="text-[13px] font-bold text-[#0f1c2b] truncate">
                            {display.title}
                          </span>
                          <span className="text-[11px] text-[#7a95b0] shrink-0">
                            {formatTimestamp(item.sent_at)}
                          </span>
                        </div>
                        <p className="text-[12px] text-[#4a6080] leading-snug">
                          {display.body}
                        </p>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
