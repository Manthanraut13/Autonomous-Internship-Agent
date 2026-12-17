export interface NextIstRunInfo {
  countdown: string;
  nextLabel: string;
  nextRunUtc: Date;
}

/**
 * Computes the next scheduled digest/agent run time.
 * Runs occur at 03:30 UTC (9:00 AM IST) and 15:30 UTC (9:00 PM IST).
 */
export function getNextIstRunInfo(now: Date = new Date()): NextIstRunInfo {
  const year = now.getUTCFullYear();
  const month = now.getUTCMonth();
  const day = now.getUTCDate();

  const candidates: Array<{ date: Date; label: string }> = [
    { date: new Date(Date.UTC(year, month, day, 3, 30, 0, 0)), label: '9:00 AM IST' },
    { date: new Date(Date.UTC(year, month, day, 15, 30, 0, 0)), label: '9:00 PM IST' },
    { date: new Date(Date.UTC(year, month, day + 1, 3, 30, 0, 0)), label: '9:00 AM IST' },
  ];

  const nowMs = now.getTime();
  const next = candidates.find((c) => c.date.getTime() > nowMs) ?? candidates[2];
  const diffMs = Math.max(0, next.date.getTime() - nowMs);
  const totalMinutes = Math.floor(diffMs / 60_000);

  let countdown: string;
  if (totalMinutes < 1) {
    countdown = '< 1m';
  } else {
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    countdown = hours > 0 ? `${hours}h ${minutes}m` : `${minutes}m`;
  }

  return {
    countdown,
    nextLabel: next.label,
    nextRunUtc: next.date,
  };
}
