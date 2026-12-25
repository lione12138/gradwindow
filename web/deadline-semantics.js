export function formatDeadlineDate(record, formattedDate, language = "en") {
  if (record?.cutoffTime) {
    const time = record.cutoffTime.replace(
      /([+-])0?(\d{1,2}):00$/,
      " (UTC$1$2)",
    );
    return `${formattedDate} ${time}`;
  }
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
  if (
    record?.cutoffTime &&
    Date.now() >= Date.parse(`${record.closesAt}T${record.cutoffTime}`)
  )
    return Math.min(-1, calendarDaysUntilDate);
  return record?.deadlineSemantics === "before"
    ? calendarDaysUntilDate - 1
    : calendarDaysUntilDate;
}
