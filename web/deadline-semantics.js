// Calendar events are all-day reminders on the last eligible civil day.
// Keep closesAt unchanged for the university's actual wording.
export function deadlineReminderDate(record) {
  if (record.deadlineSemantics !== "before") return record.closesAt;
  const day = new Date(`${record.closesAt}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() - 1);
  return day.toISOString().slice(0, 10);
}

export function formatCutoffTime(cutoffTime) {
  return cutoffTime.replace(/([+-])0?(\d{1,2}):00$/, " (UTC$1$2)");
}

export function formatDeadlineDate(record, formattedDate, language = "en") {
  if (record?.cutoffTime)
    return `${formattedDate} ${formatCutoffTime(record.cutoffTime)}`;
  if (record?.deadlineSemantics !== "before") return formattedDate;
  return language === "zh" ? `${formattedDate}前` : `Before ${formattedDate}`;
}

export function formatDeadlineRange(
  record,
  formattedOpenDate,
  formattedCloseDate,
  language = "en",
) {
  return `${formattedOpenDate} – ${formatDeadlineDate(
    record,
    formattedCloseDate,
    language,
  )}`;
}

export function deadlineDaysRemaining(record, calendarDaysUntilDate) {
  if (record?.cutoffTime) {
    const cutoff = Date.parse(`${record.closesAt}T${record.cutoffTime}`);
    // A US evening deadline can still be open on the following day in Asia.
    if (Number.isFinite(cutoff))
      return Date.now() >= cutoff
        ? Math.min(-1, calendarDaysUntilDate)
        : Math.max(0, calendarDaysUntilDate);
  }
  return record?.deadlineSemantics === "before"
    ? calendarDaysUntilDate - 1
    : calendarDaysUntilDate;
}
