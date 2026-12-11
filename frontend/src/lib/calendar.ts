// Sorting a farm's jobs into the calendar's sections. Dates are "YYYY-MM-DD", which compare correctly as text.

type CalendarTask = { status: string; due_date: string | null; completed_at: string | null };

const DONE_LIMIT = 20;

/** Today's date on this device. (`today()` in util is the UTC date, which is still yesterday early in an Indian morning.) */
export function localToday(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export const isFinished = (t: CalendarTask) => t.status === "done" || t.status === "cancelled";

export function groupTasks<T extends CalendarTask>(tasks: T[], todayIso: string): { today: T[]; week: T[]; later: T[]; done: T[] } {
  const weekEnd = addDays(todayIso, 7);
  const open = tasks.filter((t) => !isFinished(t)).sort((a, b) => (a.due_date ?? "9999").localeCompare(b.due_date ?? "9999"));
  const finishedOn = (t: T) => t.completed_at ?? t.due_date ?? "";
  return {
    today: open.filter((t) => t.due_date && t.due_date <= todayIso),
    week: open.filter((t) => t.due_date && t.due_date > todayIso && t.due_date <= weekEnd),
    later: open.filter((t) => !t.due_date || t.due_date > weekEnd),
    done: tasks.filter(isFinished).sort((a, b) => finishedOn(b).localeCompare(finishedOn(a))).slice(0, DONE_LIMIT),
  };
}
