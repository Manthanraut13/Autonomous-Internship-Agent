import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCorners,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import type { DragEndEvent, DragStartEvent } from '@dnd-kit/core';
import {
  AlertCircle,
  ExternalLink,
  GripVertical,
  Kanban,
  Sparkles,
  Zap,
} from 'lucide-react';
import { MatchDetailDrawer } from '../components/MatchDetailDrawer';
import { SkeletonCard } from '../components/SkeletonCard';
import { getMatches, updateMatchStatus } from '../lib/api';
import type {
  MatchItem,
  MatchStatusUpdateResponse,
} from '../types/api';

type TrackerStatus =
  | 'saved'
  | 'applied'
  | 'interviewing'
  | 'offer'
  | 'rejected'
  | 'archived';

interface TrackerColumnConfig {
  readonly status: TrackerStatus;
  readonly label: string;
  readonly accentClass: string;
}

const TRACKER_COLUMNS: ReadonlyArray<TrackerColumnConfig> = [
  { status: 'saved', label: 'Saved', accentClass: 'border-t-[#5b9bd5]' },
  { status: 'applied', label: 'Applied', accentClass: 'border-t-[#136299]' },
  {
    status: 'interviewing',
    label: 'Interviewing',
    accentClass: 'border-t-[#e8a94a]',
  },
  { status: 'offer', label: 'Offer', accentClass: 'border-t-[#006b5c]' },
  { status: 'rejected', label: 'Rejected', accentClass: 'border-t-[#d66b6b]' },
  { status: 'archived', label: 'Archived', accentClass: 'border-t-[#7a95b0]' },
] as const;

const STATUS_LABELS: Record<TrackerStatus, string> = {
  saved: 'Saved',
  applied: 'Applied',
  interviewing: 'Interviewing',
  offer: 'Offer',
  rejected: 'Rejected',
  archived: 'Archived',
};

const MAX_PAGES_PER_COLUMN = 5;

function isTrackerStatus(value: string): value is TrackerStatus {
  return (
    value === 'saved' ||
    value === 'applied' ||
    value === 'interviewing' ||
    value === 'offer' ||
    value === 'rejected' ||
    value === 'archived'
  );
}

function getSafeExternalUrl(raw: string | null | undefined): string | null {
  if (!raw || typeof raw !== 'string') {
    return null;
  }
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function getScoreBadgeClasses(score: number): string {
  if (score >= 80) {
    return 'bg-[#eefcf8] text-[#006b5c] border-[#8df5df]';
  }
  if (score >= 70) {
    return 'bg-[#eef4ff] text-[#136299] border-[#cfe5ff]';
  }
  if (score >= 50) {
    return 'bg-[#fff7e6] text-[#8a5300] border-[#e8a94a]/50';
  }
  return 'bg-[#ffdad6]/60 text-[#93000a] border-[#d66b6b]/50';
}

async function fetchColumnMatches(status: TrackerStatus): Promise<MatchItem[]> {
  const collected: MatchItem[] = [];
  let page = 1;

  while (page <= MAX_PAGES_PER_COLUMN) {
    const res = await getMatches({
      status,
      page,
      page_size: 100,
      sort: 'date',
    });
    collected.push(...res.items);
    if (collected.length >= res.total || res.items.length === 0) {
      break;
    }
    page += 1;
  }

  return collected;
}

interface TrackerCardContentProps {
  item: MatchItem;
  isOverlay?: boolean;
  isPending?: boolean;
  onStatusSelect?: (matchId: string, nextStatus: TrackerStatus) => void;
  onOpenDetails?: (matchId: string) => void;
}

function TrackerCardContent({
  item,
  isOverlay = false,
  isPending = false,
  onStatusSelect,
  onOpenDetails,
}: TrackerCardContentProps) {
  const displayScore = Math.round(item.ai_score ?? item.quick_score);
  const isAiReviewed = item.ai_score !== null;
  const applyHref =
    getSafeExternalUrl(item.job.apply_url) ??
    getSafeExternalUrl(item.job.canonical_url);

  return (
    <div className="space-y-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-start gap-1.5 min-w-0 flex-1">
          <GripVertical
            className="w-4 h-4 text-[#7a95b0] shrink-0 mt-0.5"
            aria-hidden="true"
          />
          <div className="min-w-0 flex-1">
            {onOpenDetails ? (
              <button
                type="button"
                disabled={isPending}
                onPointerDown={(event) => event.stopPropagation()}
                onKeyDown={(event) => event.stopPropagation()}
                onClick={() => onOpenDetails(item.id)}
                className="text-left text-[13.5px] font-bold text-[#0f1c2b] hover:text-[#136299] hover:underline leading-snug cursor-pointer disabled:cursor-wait bg-transparent border-0 p-0"
              >
                {item.job.title}
              </button>
            ) : (
              <p className="text-[13.5px] font-bold text-[#0f1c2b] leading-snug">
                {item.job.title}
              </p>
            )}
            <p className="text-[12px] text-[#4a6080] truncate">
              {item.job.company}
            </p>
          </div>
        </div>

        <span
          className={`shrink-0 px-2 py-0.5 rounded-full border text-[11.5px] font-bold ${getScoreBadgeClasses(displayScore)}`}
        >
          {displayScore}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {isAiReviewed ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-[#eefcf8] text-[#006b5c] border border-[#8df5df]">
            <Sparkles className="w-2.5 h-2.5" aria-hidden="true" />
            AI-reviewed
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-[#eef4ff] text-[#136299] border border-[#cfe5ff]">
            <Zap className="w-2.5 h-2.5" aria-hidden="true" />
            Quick Match
          </span>
        )}
        {item.job.location && (
          <span className="text-[11px] text-[#4a6080] truncate max-w-[140px]">
            {item.job.location}
          </span>
        )}
      </div>

      {!isOverlay && onStatusSelect && (
        <div className="space-y-2 pt-1">
          <select
            aria-label={`Status for ${item.job.title}`}
            disabled={isPending}
            value={isTrackerStatus(item.status) ? item.status : 'saved'}
            onPointerDown={(event) => event.stopPropagation()}
            onKeyDown={(event) => event.stopPropagation()}
            onChange={(event) => {
              const next = event.target.value;
              if (isTrackerStatus(next)) {
                onStatusSelect(item.id, next);
              }
            }}
            className="select-filter w-full !text-[12px] !py-1.5 !pl-2.5 !pr-7 disabled:opacity-60"
          >
            {TRACKER_COLUMNS.map((col) => (
              <option key={col.status} value={col.status}>
                {col.label}
              </option>
            ))}
          </select>

          <div className="flex items-center justify-between gap-2 text-[11.5px]">
            {onOpenDetails && (
              <button
                type="button"
                disabled={isPending}
                onPointerDown={(event) => event.stopPropagation()}
                onKeyDown={(event) => event.stopPropagation()}
                onClick={() => onOpenDetails(item.id)}
                className="font-semibold text-[#136299] hover:underline cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed bg-transparent border-0 p-0"
              >
                Details
              </button>
            )}
            {applyHref && (
              <a
                href={applyHref}
                target="_blank"
                rel="noopener noreferrer"
                onPointerDown={(event) => event.stopPropagation()}
                onKeyDown={(event) => event.stopPropagation()}
                className="inline-flex items-center gap-1 font-semibold text-[#4a6080] hover:text-[#136299] no-underline ml-auto"
              >
                Apply
                <ExternalLink className="w-3 h-3" aria-hidden="true" />
              </a>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

interface DraggableTrackerCardProps {
  item: MatchItem;
  isPending: boolean;
  onStatusSelect: (matchId: string, nextStatus: TrackerStatus) => void;
  onOpenDetails: (matchId: string) => void;
}

function DraggableTrackerCard({
  item,
  isPending,
  onStatusSelect,
  onOpenDetails,
}: DraggableTrackerCardProps) {
  const { attributes, listeners, setNodeRef, transform, isDragging } =
    useDraggable({
      id: item.id,
      data: { status: item.status },
      disabled: isPending,
    });

  const style = transform
    ? {
        transform: `translate3d(${transform.x}px, ${transform.y}px, 0)`,
      }
    : undefined;

  return (
    <article
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      className={`bg-[#ffffff] border border-[#d4dde8] rounded-xl p-3.5 shadow-sm transition-shadow ${
        isPending
          ? 'opacity-70 cursor-wait'
          : 'cursor-grab active:cursor-grabbing'
      } ${
        isDragging ? 'opacity-40 ring-2 ring-[#5b9bd5]' : 'hover:border-[#5b9bd5]'
      }`}
    >
      <TrackerCardContent
        item={item}
        isPending={isPending}
        onStatusSelect={onStatusSelect}
        onOpenDetails={onOpenDetails}
      />
    </article>
  );
}

interface TrackerColumnProps {
  column: TrackerColumnConfig;
  items: MatchItem[];
  pendingMatchIds: Record<string, boolean>;
  onStatusSelect: (matchId: string, nextStatus: TrackerStatus) => void;
  onOpenDetails: (matchId: string) => void;
}

function TrackerColumn({
  column,
  items,
  pendingMatchIds,
  onStatusSelect,
  onOpenDetails,
}: TrackerColumnProps) {
  const { setNodeRef, isOver } = useDroppable({
    id: column.status,
  });

  return (
    <section
      ref={setNodeRef}
      aria-label={`${column.label} column`}
      className={`min-w-[260px] flex-1 bg-[#f4f7fb] border border-[#d4dde8] border-t-4 ${column.accentClass} rounded-xl p-3 flex flex-col gap-3 transition-colors ${
        isOver ? 'bg-[#e4efff] border-[#136299]' : ''
      }`}
    >
      <header className="flex items-center justify-between gap-2 px-1">
        <h2 className="text-[13.5px] font-bold text-[#0f1c2b]">
          {column.label}
        </h2>
        <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-[#ffffff] border border-[#d4dde8] text-[#4a6080]">
          {items.length}
        </span>
      </header>

      <div className="flex-1 space-y-2.5 min-h-[120px]">
        {items.length === 0 ? (
          <div className="border border-dashed border-[#c1c7d1] rounded-lg p-4 text-center text-[12px] text-[#7a95b0]">
            No roles in {column.label}
          </div>
        ) : (
          items.map((item) => (
            <DraggableTrackerCard
              key={item.id}
              item={item}
              isPending={Boolean(pendingMatchIds[item.id])}
              onStatusSelect={onStatusSelect}
              onOpenDetails={onOpenDetails}
            />
          ))
        )}
      </div>
    </section>
  );
}

export function TrackerPage() {
  const [items, setItems] = useState<MatchItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [moveError, setMoveError] = useState<string | null>(null);
  const [activeDragId, setActiveDragId] = useState<string | null>(null);
  const [selectedMatchId, setSelectedMatchId] = useState<string | null>(null);
  const [mobileColumnFilter, setMobileColumnFilter] = useState<
    'all' | TrackerStatus
  >('all');
  const [pendingMatchIds, setPendingMatchIds] = useState<
    Record<string, boolean>
  >({});
  const [reloadSeq, setReloadSeq] = useState<number>(0);

  const pendingIdsRef = useRef<Set<string>>(new Set());
  const moveSeqRef = useRef<Map<string, number>>(new Map());

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor),
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);

    Promise.all(TRACKER_COLUMNS.map((col) => fetchColumnMatches(col.status)))
      .then((results) => {
        if (cancelled) {
          return;
        }
        const deduped = new Map<string, MatchItem>();
        for (const list of results) {
          for (const item of list) {
            if (isTrackerStatus(item.status) && !deduped.has(item.id)) {
              deduped.set(item.id, item);
            }
          }
        }
        setItems(Array.from(deduped.values()));
        setLoading(false);
      })
      .catch(() => {
        if (cancelled) {
          return;
        }
        setLoadError(
          "Couldn't load your application tracker right now. Please try again.",
        );
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [reloadSeq]);

  const columnsMap = useMemo(() => {
    const grouped: Record<TrackerStatus, MatchItem[]> = {
      saved: [],
      applied: [],
      interviewing: [],
      offer: [],
      rejected: [],
      archived: [],
    };
    for (const item of items) {
      if (isTrackerStatus(item.status)) {
        grouped[item.status].push(item);
      }
    }
    return grouped;
  }, [items]);

  const handleStatusMove = useCallback(
    async (matchId: string, nextStatus: TrackerStatus) => {
      if (pendingIdsRef.current.has(matchId)) {
        return;
      }
      const targetItem = items.find((entry) => entry.id === matchId);
      if (!targetItem || targetItem.status === nextStatus) {
        return;
      }

      const previousStatus = targetItem.status;
      const mySeq = (moveSeqRef.current.get(matchId) ?? 0) + 1;
      moveSeqRef.current.set(matchId, mySeq);
      pendingIdsRef.current.add(matchId);
      setPendingMatchIds((prev) => ({ ...prev, [matchId]: true }));
      setMoveError(null);

      setItems((prev) =>
        prev.map((entry) =>
          entry.id === matchId ? { ...entry, status: nextStatus } : entry,
        ),
      );

      try {
        const updated = await updateMatchStatus(matchId, nextStatus);
        if (moveSeqRef.current.get(matchId) !== mySeq) {
          return;
        }
        setItems((prev) =>
          prev.map((entry) =>
            entry.id === matchId
              ? {
                  ...entry,
                  status: updated.status,
                  seen_at: updated.seen_at ?? entry.seen_at,
                }
              : entry,
          ),
        );
      } catch {
        if (moveSeqRef.current.get(matchId) !== mySeq) {
          return;
        }
        setItems((prev) =>
          prev.map((entry) =>
            entry.id === matchId
              ? { ...entry, status: previousStatus }
              : entry,
          ),
        );
        setMoveError(
          `Couldn't move "${targetItem.job.title}" to ${STATUS_LABELS[nextStatus]}. Your board was restored — please try again.`,
        );
      } finally {
        if (moveSeqRef.current.get(matchId) === mySeq) {
          pendingIdsRef.current.delete(matchId);
          setPendingMatchIds((prev) => {
            const next = { ...prev };
            delete next[matchId];
            return next;
          });
        }
      }
    },
    [items],
  );

  const handleDragStart = useCallback((event: DragStartEvent) => {
    setActiveDragId(String(event.active.id));
  }, []);

  const handleDragCancel = useCallback(() => {
    setActiveDragId(null);
  }, []);

  const handleDragEnd = useCallback(
    (event: DragEndEvent) => {
      setActiveDragId(null);
      const { active, over } = event;
      if (!over) {
        return;
      }

      const overId = String(over.id);
      let targetStatus: TrackerStatus | null = null;
      if (isTrackerStatus(overId)) {
        targetStatus = overId;
      } else {
        const hoveredCard = items.find((entry) => entry.id === overId);
        if (hoveredCard && isTrackerStatus(hoveredCard.status)) {
          targetStatus = hoveredCard.status;
        }
      }

      if (targetStatus) {
        void handleStatusMove(String(active.id), targetStatus);
      }
    },
    [items, handleStatusMove],
  );

  const handleDrawerStatusChanged = useCallback(
    (updated: MatchStatusUpdateResponse) => {
      moveSeqRef.current.set(
        updated.id,
        (moveSeqRef.current.get(updated.id) ?? 0) + 1,
      );
      if (pendingIdsRef.current.delete(updated.id)) {
        setPendingMatchIds((prev) => {
          if (!prev[updated.id]) {
            return prev;
          }
          const next = { ...prev };
          delete next[updated.id];
          return next;
        });
      }
      setItems((prev) => {
        if (!isTrackerStatus(updated.status)) {
          return prev.filter((entry) => entry.id !== updated.id);
        }
        return prev.map((entry) =>
          entry.id === updated.id
            ? {
                ...entry,
                status: updated.status,
                seen_at: updated.seen_at ?? entry.seen_at,
              }
            : entry,
        );
      });
    },
    [],
  );

  const activeDragItem = useMemo(
    () =>
      activeDragId
        ? (items.find((entry) => entry.id === activeDragId) ?? null)
        : null,
    [activeDragId, items],
  );

  const visibleColumns =
    mobileColumnFilter === 'all'
      ? TRACKER_COLUMNS
      : TRACKER_COLUMNS.filter((col) => col.status === mobileColumnFilter);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">
            Application Tracker
          </h1>
          <p className="text-[13px] text-[#4a6080]">
            Drag roles across stages or use the status menu on any card to update
            progress.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#ffffff] border border-[#d4dde8] text-[12px] font-semibold text-[#4a6080]">
          <Kanban className="w-3.5 h-3.5 text-[#136299]" aria-hidden="true" />
          {items.length} tracked {items.length === 1 ? 'role' : 'roles'}
        </span>
      </header>

      <div
        className="flex flex-wrap items-center gap-1.5"
        role="group"
        aria-label="Filter tracker columns"
      >
        <button
          type="button"
          aria-pressed={mobileColumnFilter === 'all'}
          onClick={() => setMobileColumnFilter('all')}
          className={`px-3 py-1.5 rounded-full text-[12px] font-semibold border transition-colors cursor-pointer ${
            mobileColumnFilter === 'all'
              ? 'bg-[#136299] text-white border-[#136299]'
              : 'bg-[#ffffff] text-[#4a6080] border-[#d4dde8] hover:bg-[#e4efff]'
          }`}
        >
          All ({items.length})
        </button>
        {TRACKER_COLUMNS.map((col) => {
          const isSelected = mobileColumnFilter === col.status;
          const count = columnsMap[col.status].length;
          return (
            <button
              key={col.status}
              type="button"
              aria-pressed={isSelected}
              onClick={() => setMobileColumnFilter(col.status)}
              className={`px-3 py-1.5 rounded-full text-[12px] font-semibold border transition-colors cursor-pointer ${
                isSelected
                  ? 'bg-[#136299] text-white border-[#136299]'
                  : 'bg-[#ffffff] text-[#4a6080] border-[#d4dde8] hover:bg-[#e4efff]'
              }`}
            >
              {col.label} ({count})
            </button>
          );
        })}
      </div>

      {moveError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 rounded-xl px-4 py-3 text-[13px] font-medium text-[#93000a]"
        >
          <span>{moveError}</span>
          <button
            type="button"
            onClick={() => setMoveError(null)}
            className="text-[12px] font-bold underline cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      )}

      {loading && <SkeletonCard variant="tracker" count={3} />}

      {!loading && loadError && (
        <div
          role="alert"
          className="bg-[#ffdad6]/50 border border-[#ba1a1a]/30 rounded-xl p-6 text-center space-y-3"
        >
          <div className="w-10 h-10 mx-auto rounded-full bg-[#ffdad6] flex items-center justify-center text-[#93000a]">
            <AlertCircle className="w-5 h-5" aria-hidden="true" />
          </div>
          <p className="text-[14px] font-medium text-[#93000a]">{loadError}</p>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setReloadSeq((seq) => seq + 1)}
          >
            Retry
          </button>
        </div>
      )}

      {!loading && !loadError && (
        <>
          {items.length === 0 && (
            <div className="bg-[#ffffff] border border-[#d4dde8] rounded-xl p-5 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-[14px] font-bold text-[#0f1c2b]">
                  No tracked applications yet
                </h2>
                <p className="text-[12.5px] text-[#4a6080]">
                  Save or mark roles as Applied from your Matches Inbox to track
                  them across stages here.
                </p>
              </div>
              <Link to="/matches" className="btn-primary no-underline">
                Go to Matches Inbox
              </Link>
            </div>
          )}

          <DndContext
            sensors={sensors}
            collisionDetection={closestCorners}
            onDragStart={handleDragStart}
            onDragEnd={handleDragEnd}
            onDragCancel={handleDragCancel}
          >
            <div className="flex flex-col sm:flex-row gap-4 sm:overflow-x-auto pb-4">
              {visibleColumns.map((column) => (
                <TrackerColumn
                  key={column.status}
                  column={column}
                  items={columnsMap[column.status]}
                  pendingMatchIds={pendingMatchIds}
                  onStatusSelect={(matchId, nextStatus) => {
                    void handleStatusMove(matchId, nextStatus);
                  }}
                  onOpenDetails={(matchId) => setSelectedMatchId(matchId)}
                />
              ))}
            </div>

            <DragOverlay>
              {activeDragItem ? (
                <div className="bg-[#ffffff] border border-[#136299] rounded-xl p-3.5 shadow-lg w-[260px] opacity-95">
                  <TrackerCardContent item={activeDragItem} isOverlay />
                </div>
              ) : null}
            </DragOverlay>
          </DndContext>
        </>
      )}

      <MatchDetailDrawer
        matchId={selectedMatchId}
        onClose={() => setSelectedMatchId(null)}
        onStatusChanged={handleDrawerStatusChanged}
      />
    </div>
  );
}
