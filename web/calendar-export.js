import { t } from "./strings.js";
import { makeElement, makeLink, parseDate } from "./dom.js";
import { calendarTitlePrefix, calendarWarning } from "./window-provenance.js";
import { deadlineReminderDate } from "./deadline-semantics.js";

// Build "add to calendar" links and downloads for a single application window.
// Pure with respect to page state: everything derives from the record. The
// URL builders and icsFileBody are exported for the frontend contract tests.

export function numberedRound(record) {
  return /^(Stage|Round) \d+$/.test(record.round) ? record.round : "";
}

const NAMED_ROUNDS = new Set([
  "Mon Master application",
  "Programme pre-selection",
  "Programme application",
  "Selection procedure",
  "Swedish admissions round",
  "Round 1 (Early admissions)",
  "Regular admissions",
]);

export function applicationRound(record) {
  const round = record.round || "";
  if (
    NAMED_ROUNDS.has(round) ||
    round.includes("(excluding scholarships)") ||
    /\bpre-selection only$/i.test(round) ||
    /^(?:Early Action|Priority|Final) deadline$/i.test(round) ||
    /^(?:First|Second|Third) admission round$/i.test(round) ||
    /\((?:Full-time|Part-time)\)$/i.test(round) ||
    /^(?:\d+(?:st|nd|rd|th)|First|Second|Third|Priority|Final|Clearing) round$/i.test(
      round,
    )
  )
    return round;
  return numberedRound(record);
}

export function deadlineEventTitle(record) {
  const round =
    record.deadlineSemantics === "before"
      ? record.round
      : applicationRound(record);
  if (record.deadlineSemantics !== "before" && / deadline$/i.test(round))
    return `${record.school} ${record.program} ${round}`;
  const action =
    record.deadlineSemantics === "before"
      ? `submit before ${record.closesAt}`
      : "application deadline";
  return `${record.school} ${record.program}${round ? ` (${round})` : ""} ${action}`;
}

function calendarText(record, { title, notes = [] } = {}) {
  const eventTitle = title ?? deadlineEventTitle(record);
  return {
    title: `${calendarTitlePrefix(record)}${eventTitle}`,
    details: [
      calendarWarning(record),
      record.cutoffTime &&
        `Submission cutoff ${record.closesAt}T${record.cutoffTime}`,
      record.prerequisite?.text,
      record.prerequisite?.sourceUrl,
      record.deadlineSemantics === "before" &&
        `Submit before ${record.closesAt}. This reminder is on the preceding day.`,
      ...notes,
      `Application: ${record.applicationUrl}`,
      `Source: ${record.sourceUrl}`,
    ]
      .filter(Boolean)
      .join("\n"),
  };
}

function reminderRange(record) {
  const start = deadlineReminderDate(record);
  const endDate = parseDate(start);
  endDate.setUTCDate(endDate.getUTCDate() + 1);
  return [start, endDate.toISOString().slice(0, 10)];
}

export function googleCalendarUrl(record, content) {
  const [start, end] = reminderRange(record).map((day) =>
    day.replaceAll("-", ""),
  );
  const { title, details } = calendarText(record, content);
  const params = new URLSearchParams({
    action: "TEMPLATE",
    text: title,
    dates: `${start}/${end}`,
    details,
  });
  return `https://calendar.google.com/calendar/render?${params.toString()}`;
}

export function outlookCalendarUrl(record, content) {
  const [start, end] = reminderRange(record).map((day) => `${day}T00:00:00Z`);
  const { title, details } = calendarText(record, content);
  const params = new URLSearchParams({
    path: "/calendar/action/compose",
    rru: "addevent",
    startdt: start,
    enddt: end,
    subject: title,
    body: details,
    allday: "true",
  });
  return `https://outlook.live.com/calendar/0/deeplink/compose?${params.toString()}`;
}

export function icsEventLines(record, now = new Date(), content) {
  const [start, end] = reminderRange(record).map((day) =>
    day.replaceAll("-", ""),
  );
  const { title, details } = calendarText(record, content);
  const escapeIcs = (value) =>
    value
      .replaceAll("\\", "\\\\")
      .replaceAll("\n", "\\n")
      .replaceAll(",", "\\,")
      .replaceAll(";", "\\;");
  return [
    "BEGIN:VEVENT",
    `UID:${record.id}@gradwindow`,
    `DTSTAMP:${now.toISOString().replaceAll(/[-:]/g, "").split(".")[0]}Z`,
    `DTSTART;VALUE=DATE:${start}`,
    `DTEND;VALUE=DATE:${end}`,
    `SUMMARY:${escapeIcs(title)}`,
    `DESCRIPTION:${escapeIcs(details)}`,
    `URL:${record.applicationUrl}`,
    "END:VEVENT",
  ];
}

export function icsFileBody(record, now = new Date(), content) {
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//GradWindow//Application Deadline//CN",
    ...icsEventLines(record, now, content),
    "END:VCALENDAR",
  ].join("\r\n");
}

function downloadIcs(record, content) {
  const body = icsFileBody(record, new Date(), content);
  const blob = new Blob([body], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${record.id}-deadline.ics`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function makeCalendarMenu(
  record,
  { translate = t, deferOptions = false, ...content } = {},
) {
  const menu = makeElement("details", { className: "calendar-menu" });
  const summary = makeElement("summary", {
    className: "calendar-menu-trigger",
    title: translate("calendarOptions"),
  });
  summary.setAttribute("aria-label", translate("addCalendar"));
  summary.append(
    makeElement("span", { className: "calendar-menu-icon" }),
    makeElement("span", {
      className: "calendar-menu-label",
      text: translate("addCalendar"),
    }),
  );
  menu.append(summary);
  const populate = () =>
    appendCalendarOptions(menu, summary, record, translate, content);
  // A broad search can show hundreds of rows. Generate calendar URLs and
  // download handlers only for the menus that the visitor actually opens.
  if (deferOptions) menu.addEventListener("toggle", populate, { once: true });
  else populate();
  return menu;
}

function appendCalendarOptions(menu, summary, record, translate, content) {
  const options = makeElement("div", { className: "calendar-menu-options" });
  const makeDownloadOption = (label) => {
    const button = makeElement("button", {
      className: "calendar-menu-item",
      text: label,
      title: translate("downloadIcs"),
    });
    button.type = "button";
    button.addEventListener("click", () => {
      downloadIcs(record, content);
      menu.open = false;
      summary.focus();
    });
    return button;
  };
  options.append(
    makeLink(
      translate("googleCalendar"),
      googleCalendarUrl(record, content),
      "calendar-menu-item",
    ),
    makeLink(
      translate("outlookCalendar"),
      outlookCalendarUrl(record, content),
      "calendar-menu-item",
    ),
    makeDownloadOption(translate("appleCalendar")),
    makeDownloadOption(translate("androidCalendar")),
    makeDownloadOption(translate("downloadIcs")),
  );
  menu.append(options);
}
