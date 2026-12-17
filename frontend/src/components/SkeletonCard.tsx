export type SkeletonVariant = 'match' | 'tracker' | 'panel' | 'list';

export interface SkeletonCardProps {
  variant?: SkeletonVariant;
  count?: number;
  className?: string;
}

export function SkeletonCard({
  variant = 'match',
  count = 3,
  className = '',
}: SkeletonCardProps) {
  const items = Array.from({ length: count }, (_, idx) => idx);

  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Loading content"
      className={`space-y-3 ${className}`.trim()}
    >
      <span className="sr-only">Loading...</span>

      {variant === 'match' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {items.map((idx) => (
            <div
              key={idx}
              className="bg-[#ffffff] border border-[#d4dde8] rounded-xl p-5 space-y-4"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 space-y-2">
                  <div className="skeleton-shimmer h-5 w-2/3 rounded" />
                  <div className="skeleton-shimmer h-3.5 w-1/2 rounded" />
                </div>
                <div className="skeleton-shimmer w-12 h-12 rounded-full shrink-0" />
              </div>
              <div className="flex gap-2">
                <div className="skeleton-shimmer h-6 w-20 rounded-md" />
                <div className="skeleton-shimmer h-6 w-24 rounded-md" />
                <div className="skeleton-shimmer h-6 w-16 rounded-md" />
              </div>
              <div className="space-y-2">
                <div className="skeleton-shimmer h-3 w-full rounded" />
                <div className="skeleton-shimmer h-3 w-4/5 rounded" />
              </div>
              <div className="flex justify-between pt-2 border-t border-[#e4efff]">
                <div className="skeleton-shimmer h-8 w-24 rounded-lg" />
                <div className="skeleton-shimmer h-8 w-28 rounded-lg" />
              </div>
            </div>
          ))}
        </div>
      )}

      {variant === 'tracker' && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {items.map((idx) => (
            <div
              key={idx}
              className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 space-y-3"
            >
              <div className="flex items-center justify-between">
                <div className="skeleton-shimmer h-4 w-24 rounded" />
                <div className="skeleton-shimmer h-5 w-8 rounded-full" />
              </div>
              {[0, 1].map((cardIdx) => (
                <div
                  key={cardIdx}
                  className="bg-[#ffffff] border border-[#d4dde8] rounded-lg p-3 space-y-2"
                >
                  <div className="skeleton-shimmer h-4 w-3/4 rounded" />
                  <div className="skeleton-shimmer h-3 w-1/2 rounded" />
                  <div className="skeleton-shimmer h-7 w-full rounded-md" />
                </div>
              ))}
            </div>
          ))}
        </div>
      )}

      {variant === 'panel' && (
        <div className="space-y-4">
          {items.map((idx) => (
            <div
              key={idx}
              className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 space-y-4"
            >
              <div className="skeleton-shimmer h-5 w-48 rounded" />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <div className="skeleton-shimmer h-3 w-24 rounded" />
                  <div className="skeleton-shimmer h-10 w-full rounded-lg" />
                </div>
                <div className="space-y-2">
                  <div className="skeleton-shimmer h-3 w-28 rounded" />
                  <div className="skeleton-shimmer h-10 w-full rounded-lg" />
                </div>
              </div>
              <div className="skeleton-shimmer h-10 w-36 rounded-lg" />
            </div>
          ))}
        </div>
      )}

      {variant === 'list' && (
        <div className="space-y-2.5">
          {items.map((idx) => (
            <div
              key={idx}
              className="bg-[#ffffff] border border-[#d4dde8] rounded-lg p-3 flex items-start gap-3"
            >
              <div className="skeleton-shimmer w-2.5 h-2.5 rounded-full mt-1.5 shrink-0" />
              <div className="flex-1 space-y-2">
                <div className="skeleton-shimmer h-3.5 w-3/4 rounded" />
                <div className="skeleton-shimmer h-3 w-1/2 rounded" />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
