import { deadlineDaysRemaining } from "./deadline-semantics.js";

export const UPCOMING_WINDOW_DAYS = 30;

const DAY_MS = 86_400_000;
// Thousands of windows share a few hundred ISO days. Cache only their UTC
// timestamps, never a status, today's local date or a cutoff decision.
const midnight = new Map();

function parseUtcDate(value) {
  if (!midnight.has(value))
    midnight.set(value, Date.parse(`${value}T00:00:00Z`));
  return midnight.get(value);
}

function localCalendarDate() {
  const now = new Date();
  return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
}

export function getApplicationStatus(
  record,
  today = localCalendarDate(),
  upcomingWindowDays = UPCOMING_WINDOW_DAYS,
) {
  if (!record.opensAt || !record.closesAt) return "unknown";

  const opens = parseUtcDate(record.opensAt);
  const closes = parseUtcDate(record.closesAt);
  const calendarDays = Math.ceil((closes - today) / DAY_MS);
  if (deadlineDaysRemaining(record, calendarDays) < 0) return "closed";
  if (today >= opens) return "open";

  const daysToOpen = Math.ceil((opens - today) / DAY_MS);
  return daysToOpen <= upcomingWindowDays ? "upcoming" : "future";
}

// Keep each render's counts and displayed rows on the same side of a
// deadline. The groups are short-lived, never cached across clock changes.
export function groupApplicationsByStatus(
  records,
  statusForRecord = getApplicationStatus,
) {
  const groups = { open: [], upcoming: [], future: [], closed: [] };
  const universityIds = {
    open: new Set(),
    upcoming: new Set(),
    future: new Set(),
    closed: new Set(),
  };
  records.forEach((record) => {
    const status = statusForRecord(record);
    if (!Object.hasOwn(groups, status)) return;
    groups[status].push(record);
    if (record.universityId) universityIds[status].add(record.universityId);
  });
  const counts = Object.fromEntries(
    Object.entries(universityIds).map(([status, ids]) => [status, ids.size]),
  );
  return { groups, counts };
}

export function countUniversitiesByStatus(records, statusForRecord) {
  return groupApplicationsByStatus(records, statusForRecord).counts;
}
