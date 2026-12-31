export function isPredictedRecord(record) {
  return record?.dataStatus === "predicted";
}

export function isRecurringPolicyRecord(record) {
  return record?.dataStatus === "recurring";
}

export function recordProvenance(record) {
  if ((record.trustStatus || "current") !== "current") return "review";
  if (isPredictedRecord(record)) return "predicted";
  if (isRecurringPolicyRecord(record)) return "recurring";
  return "official";
}

export function groupRecordsByProvenance(records) {
  const groups = { official: [], recurring: [], predicted: [], review: [] };
  for (const record of records) groups[recordProvenance(record)].push(record);
  return Object.entries(groups)
    .filter(([, rows]) => rows.length)
    .map(([kind, rows]) => ({ kind, records: rows }));
}

export function calendarTitlePrefix(record) {
  if (isPredictedRecord(record)) return "[ESTIMATE] ";
  if (isRecurringPolicyRecord(record)) return "[RECURRING POLICY] ";
  return "";
}

export function calendarWarning(record) {
  if (isPredictedRecord(record)) {
    return "Unofficial calendar-date estimate. Confirm on the official website before applying.";
  }
  if (isRecurringPolicyRecord(record)) {
    return (
      "Official recurring day/month policy; GradWindow mapped the cycle year. " +
      "Confirm the year on the official website before applying."
    );
  }
  return "";
}
