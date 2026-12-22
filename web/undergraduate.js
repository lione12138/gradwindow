import { makeCalendarMenu } from "./calendar-export.js";
import {
  deadlineDaysRemaining,
  formatDeadlineDate,
} from "./deadline-semantics.js";
import { makeElement, makeLink, parseDate } from "./dom.js";
import { translate } from "./i18n.js";
import { countryLabel, regionLabel, schoolLabels } from "./localization.js";
import { countUniversitiesByStatus, getApplicationStatus } from "./status.js";
import {
  appendDeadlineDivider,
  bindBoardControls,
  bindDirectorySearch,
  boardDateFormatter,
  createSchoolPagination,
  createTrackerTable,
  formatRank,
  makeCell,
  makeSchoolDisplay,
  makeSchoolGroupSummary,
  paginateSchools,
  universityCountText,
  updateBoardControls,
  windowCountText,
} from "./tracker-table.js";
import { groupWindowRecordsForDisplay } from "./window-grouping.js";

const search = document.getElementById("undergraduate-search");
const statusFilter = document.getElementById("undergraduate-status");
const mobileStatus = document.getElementById("mobile-status");
const boardButtons = document.querySelectorAll("[data-board-mode]");
const regionFilter = document.getElementById("undergraduate-region");
const countryFilter = document.getElementById("undergraduate-country");
const intakeFilter = document.getElementById("undergraduate-intake");
const sortFilter = document.getElementById("undergraduate-sort");
const count = document.getElementById("undergraduate-count");
const results = document.getElementById("undergraduate-results");
const empty = document.getElementById("undergraduate-empty");
const groupActions = document.getElementById("undergraduate-group-actions");
const expand = document.getElementById("undergraduate-expand");
const collapse = document.getElementById("undergraduate-collapse");
const languageToggle = document.getElementById("language-toggle");
const themeToggle = document.getElementById("theme-toggle");
const guides = new Map(
  JSON.parse(document.getElementById("undergraduate-guides").textContent).map(
    (guide) => [guide.universityId, normalizeCountry(guide)],
  ),
);
const statusLabels = {
  all: "statusAll",
  open: "statusOpen",
  upcoming: "statusUpcoming",
  future: "statusFuture",
  closed: "undergraduateDeadlinePassed",
};
const expandedGroups = new Set();
const schoolNames = new Set();
const statusButtons = new Map();
let selectedStatus = "all";
let language =
  localStorage.getItem("gradwindow:language") === "zh" ? "zh" : "en";
let records = null;
let loadFailed = false;
const pages = new Map();
let byDeadline =
  new URL(location.href).searchParams.get("group") === "deadline";
let visibleGroups = [];

function t(key) {
  return translate(language, key);
}

function namesForSchool(record) {
  const aliases = guides.get(record.universityId)?.aliases || [];
  return [record.school, record.schoolZh, ...aliases];
}

// A full school name such as UCL should not match "Nuclear Engineering".
function matchesText(value, query) {
  const text = value.toLowerCase();
  return schoolNames.has(query) ? text === query : text.includes(query);
}

function matchesSchool(record, query) {
  return namesForSchool(record).some((name) => matchesText(name, query));
}

function matchesProgramme(record, query) {
  return [record.scope, record.scopeZh].some((name) =>
    matchesText(name, query),
  );
}

// Programme pages have no dates. A match such as Architectural Design must
// never inherit another department's deadlines or calendar actions.
function matchingGuides() {
  const query = search.value.trim().toLowerCase();
  if (!query || intakeFilter.value !== "all") return [];
  const matches = [];
  for (const guide of guides.values()) {
    if (!matchesLocation(guide)) continue;
    const schoolMatch = matchesSchool(guide, query);
    const named = (item) =>
      [item.name, item.nameZh].some((name) => matchesText(name, query));
    const subjects = guide.subjects
      .map((subject) => ({
        ...subject,
        programmes:
          schoolMatch || named(subject)
            ? subject.programmes
            : subject.programmes.filter(named),
      }))
      .filter((subject) => subject.programmes.length);
    if (subjects.length) matches.push({ ...guide, subjects });
  }
  return matches;
}

function renderGuide(guide) {
  const section = makeElement("section", { className: "undergraduate-guide" });
  const name = (item) => (language === "zh" ? item.nameZh : item.name);
  const total = guide.subjects.reduce(
    (sum, subject) => sum + subject.programmes.length,
    0,
  );
  const heading = makeElement("h3", {
    text: `${schoolLabels(guide, language).primary} · ${t("undergraduateProgrammePages")} (${total})`,
  });
  section.append(heading);
  for (const subject of guide.subjects) {
    const group = makeElement("div");
    const title =
      language === "zh"
        ? name(subject) + t("undergraduateAdmissions")
        : `${name(subject)} ${t("undergraduateAdmissions")}`;
    group.append(makeLink(title, subject.admissionsUrl));
    const list = makeElement("ul");
    for (const programme of subject.programmes) {
      const item = makeElement("li");
      item.append(
        makeLink(name(programme), programme.url),
        makeElement("span", { text: t(`teaching-${programme.language}`) }),
      );
      list.append(item);
    }
    group.append(list);
    section.append(group);
  }
  const note = makeElement("p", {
    text: language === "zh" ? guide.noteZh : guide.note,
  });
  note.append(
    " ",
    makeLink(t("undergraduateEligibilitySource"), guide.eligibilitySourceUrl),
  );
  section.append(note);
  return section;
}

function populateFilter(select, options) {
  const selected = select.value;
  select.replaceChildren(
    select.options[0],
    ...options.map(([value, label]) => new Option(label, value)),
  );
  select.value = selected;
  if (select.selectedIndex === -1) select.selectedIndex = 0;
}

// The shared directory uses both short and ranking-specific country names.
function normalizeCountry(record) {
  if (record.country === "China")
    return { ...record, country: "China (Mainland)" };
  if (record.country === "Hong Kong")
    return { ...record, country: "Hong Kong SAR" };
  return record;
}

function matchesRegion({ region }) {
  return regionFilter.value === "all" || regionFilter.value === region;
}

function matchesLocation(record) {
  return (
    matchesRegion(record) &&
    (countryFilter.value === "all" || countryFilter.value === record.country)
  );
}

function refreshCountryOptions() {
  if (!records) return;
  const countries = new Set(
    records
      .filter(matchesRegion)
      .map(({ country }) => country)
      .filter(Boolean),
  );
  const options = [...countries]
    .map((country) => [country, countryLabel(country, language)])
    .sort(([, a], [, b]) => a.localeCompare(b, document.documentElement.lang));
  populateFilter(countryFilter, options);
}

function refreshFilterOptions() {
  if (!records) return;
  const regions = [
    ...new Set(records.map(({ region }) => region).filter(Boolean)),
  ];
  const intakes = new Map(
    records.map(({ intake, intakeZh }) => [
      intake,
      language === "zh" ? intakeZh : intake,
    ]),
  );
  populateFilter(
    regionFilter,
    regions.sort().map((region) => [region, regionLabel(region, language)]),
  );
  refreshCountryOptions();
  populateFilter(intakeFilter, [...intakes].sort());
}

function applyLanguage() {
  document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
  document.title = `${t("undergraduateTitle")} | GradWindow`;
  languageToggle.textContent = language === "zh" ? "EN" : "中文";
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
    node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
  });
  search.placeholder = t("programmeSearch");
  refreshFilterOptions();
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeToggle.textContent = theme === "dark" ? "☀" : "☾";
}

function dateStack(value, label, formatter, deadlineRecord) {
  const stack = document.createDocumentFragment();
  const date = makeElement("time", {
    className: "date-primary",
    text: formatDeadlineDate(
      deadlineRecord,
      formatter.format(parseDate(value)),
      language,
    ),
  });
  date.dateTime = value;
  stack.append(date);
  if (label)
    stack.append(
      makeElement("span", { className: "date-secondary", text: label }),
    );
  return stack;
}

function admissionsStatus(record) {
  const status = getApplicationStatus(record);
  return t(
    status === "closed" && record.round === "equal-consideration"
      ? "undergraduateEqualConsiderationPassed"
      : statusLabels[status],
  );
}

function programmeContent(record, { scope, intake, round }) {
  const content = document.createDocumentFragment();
  content.append(
    makeElement("span", {
      className: "application-action-summary",
      text: admissionsStatus(record),
    }),
    makeLink(scope, record.sourceUrl, "program-link date-primary"),
    makeElement("span", {
      className: "date-secondary",
      text: `${intake} · ${round}`,
    }),
  );
  return content;
}

function sourceLinks(record) {
  const links = document.createDocumentFragment();
  links.append(
    makeLink(t("undergraduateDeadlineSource"), record.sourceUrl, "source-link"),
  );
  if (record.openingSourceUrl !== record.sourceUrl) {
    links.append(
      makeLink(
        t("undergraduateOpeningSource"),
        record.openingSourceUrl,
        "source-link",
      ),
    );
  }
  if (record.eligibilitySourceUrl !== record.sourceUrl) {
    links.append(
      makeLink(
        t("undergraduateEligibilitySource"),
        record.eligibilitySourceUrl,
        "source-link",
      ),
    );
  }
  return links;
}

function applicationRow(
  record,
  { programme, opening, deadline, action, source },
) {
  const row = makeElement("tr", { className: "window-card-row" });
  const rankDisplay = record.rankDisplay ?? record.qsRank;
  const sourceCell = makeCell(t("dataSource"), source);
  sourceCell.className = "application-source-cell";
  row.append(
    makeCell(
      t("undergraduateQsRank"),
      rankDisplay != null &&
        makeElement("span", { className: "rank-prefix", text: "QS" }),
      makeElement("span", {
        className: "rank-cell",
        text: rankDisplay == null ? "—" : formatRank(rankDisplay),
      }),
    ),
    makeCell(t("universityEntry"), makeSchoolDisplay(record, language)),
    makeCell(t("programmeIntake"), programme),
    makeCell(
      t("applicantGroup"),
      makeElement("span", {
        className: "applicant-category",
        text: t("undergraduateInternational"),
      }),
    ),
    makeCell(t("undergraduateOpens"), opening),
    makeCell(t("undergraduateCloses"), deadline),
    makeCell(t("graduateApplication"), action),
    sourceCell,
  );
  return row;
}

function renderWindow(record, formatter) {
  const scope = language === "zh" ? record.scopeZh : record.scope;
  const intake = language === "zh" ? record.intakeZh : record.intake;
  const round = t(`undergraduateRound-${record.round}`);
  const equalConsideration = record.round === "equal-consideration";
  const deadlineLabel = t(
    equalConsideration
      ? "undergraduateEqualConsiderationCloses"
      : "undergraduateCloses",
  );
  const school = schoolLabels(record, language).primary;
  const action = makeElement("div", {
    className: "undergraduate-window-actions",
  });
  action.append(
    makeLink(
      t("undergraduateApply"),
      record.applicationUrl,
      "undergraduate-apply",
    ),
    makeCalendarMenu(record, {
      translate: t,
      title: `${school} · ${scope} · ${deadlineLabel}`,
      notes: [`${intake} · ${round}`, t("undergraduateCalendarTimeNote")],
    }),
  );
  const row = applicationRow(record, {
    programme: programmeContent(record, { scope, intake, round }),
    opening: dateStack(record.opensAt, t("undergraduateOpens"), formatter),
    deadline: dateStack(
      record.closesAt,
      equalConsideration ? deadlineLabel : "",
      formatter,
      record,
    ),
    action,
    source: sourceLinks(record),
  });
  row.classList.add("undergraduate-window-row");
  return row;
}

function renderUniversity(tbody, group, formatter, shownGuides) {
  const windows = group.records;
  const expanded = expandedGroups.has(group.key);
  const { summary, toggle } = makeSchoolGroupSummary(
    windows.every((record) => record.round.startsWith("remaining-places-"))
      ? null
      : new Set(windows.map(({ scope }) => scope)).size,
    windows.length,
    expanded,
    t,
  );
  const active = windows.filter(
    (record) => getApplicationStatus(record) !== "closed",
  );
  const dateWindows = active.length ? active : windows;
  const opening = dateWindows.map(({ opensAt }) => opensAt).sort()[0];
  const next = dateWindows.reduce((best, record) =>
    (
      active.length
        ? record.closesAt < best.closesAt
        : record.closesAt > best.closesAt
    )
      ? record
      : best,
  );
  const now = new Date();
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const days = deadlineDaysRemaining(
    next,
    (parseDate(next.closesAt) - today) / 86400000,
  );
  const open = getApplicationStatus(next) === "open";
  let note = admissionsStatus(next);
  if (next.round.startsWith("remaining-places-")) {
    note = t("undergraduateRemaining");
  } else if (next.round === "pre-selection") {
    note = t("undergraduateRound-pre-selection");
  } else if (open && next.round === "equal-consideration") {
    note = t("undergraduateRound-equal-consideration");
  } else if (open) {
    note =
      days === 0
        ? t("dueToday")
        : days === 1
          ? t("dueTomorrow")
          : `${days} ${t("daysLeft")}`;
  }
  const row = applicationRow(windows[0], {
    programme: summary,
    opening: dateStack(opening, t("earliestOpening"), formatter),
    deadline: dateStack(next.closesAt, note, formatter, next),
    action: makeElement("span", { text: "—" }),
    source: makeElement("span", {
      className: "source-badge discovered school-group-source",
      text: t("verifiedDates"),
    }),
  });
  row.classList.add(
    "university-group-parent",
    `university-group-parent--${expanded ? "expanded" : "collapsed"}`,
  );
  row.dataset.groupKey = group.key;
  if (open && days <= 7) row.classList.add("closing-week");
  row.dataset.groupState = expanded ? "expanded" : "collapsed";
  toggle.addEventListener("click", () => {
    if (expanded) expandedGroups.delete(group.key);
    else expandedGroups.add(group.key);
    render();
    results
      .querySelector(
        `[data-group-key="${CSS.escape(group.key)}"] .university-group-toggle`,
      )
      ?.focus({ preventScroll: true });
  });
  row.addEventListener("click", (event) => {
    if (!event.target.closest("a, button")) toggle.click();
  });
  tbody.append(row);
  if (expanded) {
    const guide = guides.get(group.universityId);
    if (
      guide &&
      selectedStatus === "all" &&
      intakeFilter.value === "all" &&
      !shownGuides.some(
        ({ universityId }) => universityId === group.universityId,
      )
    ) {
      const guideRow = tbody.insertRow();
      guideRow.className = "undergraduate-guide-row";
      const cell = guideRow.insertCell();
      cell.colSpan = 8;
      cell.append(renderGuide(guide));
    }
    const children = windows.map((record) => renderWindow(record, formatter));
    children.forEach((child) => {
      child.classList.add("university-group-child");
      child.dataset.universityGroup = group.universityId;
    });
    children[0].classList.add("university-group-child--first");
    children.at(-1).classList.add("university-group-child--last");
    tbody.append(...children);
  }
}

function filteredWindows() {
  const query = search.value.trim().toLowerCase();
  return records.filter((record) => {
    if (!matchesLocation(record)) return false;
    if (intakeFilter.value !== "all" && intakeFilter.value !== record.intake)
      return false;
    return (
      matchesSchool(record, query) ||
      matchesProgramme(record, query) ||
      matchesText(record.country, query) ||
      matchesText(countryLabel(record.country, "zh"), query)
    );
  });
}

function updateStatusButtons(windows, directories = []) {
  const counts = countUniversitiesByStatus(windows);
  counts.all = new Set(
    [...windows, ...directories].map(({ universityId }) => universityId),
  ).size;
  for (const [status, { button, option }] of statusButtons) {
    const active = status === selectedStatus;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
    button.firstChild.textContent = t(statusLabels[status]);
    button.lastChild.textContent = counts[status];
    option.textContent = t(statusLabels[status]);
  }
  mobileStatus.value = selectedStatus;
  return counts[selectedStatus];
}

function compareWindows(a, b) {
  const dateField = { opens: "opensAt", deadline: "closesAt" }[
    sortFilter.value
  ];
  const dateOrder = dateField ? a[dateField].localeCompare(b[dateField]) : 0;
  return (
    dateOrder ||
    (a.qsRank ?? Infinity) - (b.qsRank ?? Infinity) ||
    a.school.localeCompare(b.school) ||
    a.scope.localeCompare(b.scope) ||
    b.closesAt.localeCompare(a.closesAt)
  );
}

function renderFirstPage() {
  pages.clear();
  render();
}

function changePage(status, page) {
  pages.set(status, page);
  render();
  const heading = results.querySelector(
    `[data-status="${status}"] .group-heading h3`,
  );
  // A single group omits its heading on narrow screens.
  const target = heading?.getClientRects().length ? heading : count;
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "start" });
}

function render() {
  boardButtons.forEach((button) => {
    button.setAttribute(
      "aria-pressed",
      String((button.dataset.boardMode === "deadline") === byDeadline),
    );
  });
  if (records === null) {
    updateStatusButtons([]);
    count.textContent = t(
      loadFailed ? "undergraduateLoadError" : "undergraduateLoading",
    );
    return;
  }
  const windows = filteredWindows();
  const directories = matchingGuides();
  const schoolCount = updateStatusButtons(windows, directories);
  const shownGuides = selectedStatus === "all" ? directories : [];
  const matches = windows
    .filter(
      (record) =>
        selectedStatus === "all" ||
        getApplicationStatus(record) === selectedStatus,
    )
    .sort(compareWindows);
  const groups = groupWindowRecordsForDisplay(matches);
  document.getElementById("school-date-label").hidden =
    byDeadline || !matches.length || selectedStatus === "closed";
  groupActions.hidden = byDeadline || !groups.length;
  updateBoardControls(
    t,
    schoolCount,
    [regionFilter, countryFilter, intakeFilter].some(
      (filter) => filter.value !== "all",
    ) || sortFilter.value !== "rank",
  );
  const windowCount = windowCountText(matches.length, t);
  count.replaceChildren(
    makeElement("strong", { text: universityCountText(schoolCount, t) }),
    makeElement("span", { text: "·" }),
    makeElement("span", { text: windowCount }),
  );
  empty.hidden = matches.length > 0 || shownGuides.length > 0;
  results.replaceChildren(...shownGuides.map(renderGuide));
  if (!matches.length) return;

  const formatter = boardDateFormatter(language);
  if (!byDeadline) {
    renderSection(selectedStatus, groups, formatter, shownGuides);
    return;
  }
  // As on the master's board, keep active deadlines above closed rounds.
  // A popular date may span pages, so paginate windows and repeat its heading.
  matches.sort((a, b) => a.closesAt.localeCompare(b.closesAt));
  for (const status of ["open", "upcoming", "future", "closed"]) {
    const rows = matches.filter(
      (record) => getApplicationStatus(record) === status,
    );
    if (rows.length) renderSection(status, rows, formatter);
  }
}

function renderSection(status, items, formatter, shownGuides = []) {
  const pagination = paginateSchools(items, pages.get(status));
  pages.set(status, pagination.page);
  const { section, tbody } = createTrackerTable({
    status,
    heading: {
      title: `${t("verifiedDates")} · ${t(statusLabels[status])}`,
      description: t("undergraduateInternational"),
    },
    countLabel: byDeadline
      ? windowCountText(items.length, t)
      : universityCountText(items.length, t),
    columns: [
      { label: t("undergraduateQsRank"), sort: "rank" },
      t("universityEntry"),
      t("programmeIntake"),
      t("applicantGroup"),
      { label: t("undergraduateOpens"), sort: "opens" },
      { label: t("undergraduateCloses"), sort: "deadline" },
      t("graduateApplication"),
      t("dataSource"),
    ],
    tableClass: byDeadline
      ? "undergraduate-table deadline-table"
      : "undergraduate-table",
    sort: sortFilter.value,
    onSort(sort) {
      sortFilter.value = sort;
      renderFirstPage();
      results
        .querySelector(`[data-status="${status}"] [data-sort="${sort}"]`)
        ?.focus({ preventScroll: true });
    },
  });
  if (byDeadline) {
    let previousDate;
    for (const record of pagination.items) {
      if (previousDate !== record.closesAt) {
        appendDeadlineDivider(
          tbody,
          record.closesAt,
          formatter.format(parseDate(record.closesAt)),
        );
        previousDate = record.closesAt;
      }
      tbody.append(renderWindow(record, formatter));
    }
  } else {
    visibleGroups = pagination.items;
    expand.disabled = visibleGroups.every(({ key }) => expandedGroups.has(key));
    collapse.disabled = visibleGroups.every(
      ({ key }) => !expandedGroups.has(key),
    );
    visibleGroups.forEach((group) =>
      renderUniversity(tbody, group, formatter, shownGuides),
    );
  }
  section.append(
    createSchoolPagination(pagination, t, (page) => changePage(status, page)),
  );
  results.append(section);
}

async function loadWindows() {
  try {
    const response = await fetch("./data/undergraduate-applications.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    records = (await response.json()).map(normalizeCountry);
    for (const school of [...records, ...guides.values()]) {
      for (const name of namesForSchool(school))
        schoolNames.add(name.toLowerCase());
    }
    refreshFilterOptions();
    expandSearchMatches();
  } catch {
    loadFailed = true;
  }
  render();
}

Object.keys(statusLabels).forEach((status) => {
  const option = new Option("", status);
  mobileStatus.append(option);
  const button = makeElement("button", { className: "status-tab" });
  button.type = "button";
  button.dataset.status = status;
  button.append(makeElement("span"), makeElement("span"));
  button.addEventListener("click", () => {
    selectedStatus = status;
    renderFirstPage();
  });
  statusButtons.set(status, { button, option });
  statusFilter.append(button);
});
mobileStatus.addEventListener("change", () => {
  selectedStatus = mobileStatus.value;
  renderFirstPage();
});
boardButtons.forEach((button) =>
  button.addEventListener("click", () => {
    const nextMode = button.dataset.boardMode === "deadline";
    if (nextMode === byDeadline) return;
    byDeadline = nextMode;
    const url = new URL(location.href);
    if (byDeadline) url.searchParams.set("group", "deadline");
    else url.searchParams.delete("group");
    history.replaceState(history.state, "", url);
    renderFirstPage();
  }),
);
languageToggle.addEventListener("click", () => {
  language = language === "zh" ? "en" : "zh";
  localStorage.setItem("gradwindow:language", language);
  applyLanguage();
  render();
});
themeToggle.addEventListener("click", () => {
  const theme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("gradwindow:theme", theme);
  applyTheme(theme);
});
expand.addEventListener("click", () => {
  visibleGroups.forEach(({ key }) => expandedGroups.add(key));
  render();
  collapse.focus();
});
collapse.addEventListener("click", () => {
  visibleGroups.forEach(({ key }) => expandedGroups.delete(key));
  render();
  expand.focus();
});
function expandSearchMatches() {
  expandedGroups.clear();
  const query = search.value.trim().toLowerCase();
  if (query && records) {
    const scopes = records.filter(
      (record) =>
        matchesProgramme(record, query) ||
        (guides.has(record.universityId) && matchesSchool(record, query)),
    );
    for (const { key } of groupWindowRecordsForDisplay(scopes))
      expandedGroups.add(key);
  }
}
bindDirectorySearch(search, () => {
  expandSearchMatches();
  renderFirstPage();
});
regionFilter.addEventListener("change", () => {
  refreshCountryOptions();
  renderFirstPage();
});
[countryFilter, intakeFilter, sortFilter].forEach((filter) =>
  filter.addEventListener("change", renderFirstPage),
);
bindBoardControls(t);
applyLanguage();
applyTheme(
  localStorage.getItem("gradwindow:theme") === "dark" ? "dark" : "light",
);
render();
loadWindows();
