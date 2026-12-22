import { makeCalendarMenu } from "./calendar-export.js";
import { makeElement, makeLink, parseDate } from "./dom.js";
import { translate, translateTracker } from "./i18n.js";
import { countryLabel } from "./localization.js";
import { getApplicationStatus } from "./status.js";
import {
  bindBoardControls,
  bindDirectorySearch,
  boardDateFormatter,
  createTrackerTable,
  makeCell,
  makeSchoolGroupSummary,
  updateBoardControls,
  windowCountText,
} from "./tracker-table.js";

const { schools, verifiedAt } = JSON.parse(
  document.getElementById("medical-data").textContent,
);
const search = document.getElementById("medical-search");
const route = document.getElementById("mobile-status");
const country = document.getElementById("medical-country");
const dates = document.getElementById("medical-status");
const filters = { route, country, status: dates };
const results = document.getElementById("medical-results");
const expand = document.getElementById("medical-expand");
const collapse = document.getElementById("medical-collapse");
const modes = document.querySelectorAll("[data-board-mode]");
const expanded = new Set();
const params = new URL(location.href).searchParams;
let byDeadline = params.get("group") === "deadline";
const languageToggle = document.getElementById("language-toggle");
const themeToggle = document.getElementById("theme-toggle");
let language =
  localStorage.getItem("gradwindow:language") === "zh" ? "zh" : "en";

function t(key) {
  return translate(language, key);
}

function searchText(value) {
  return value
    .normalize("NFD")
    .replace(/\p{Mark}/gu, "")
    .toLocaleLowerCase();
}

const local = (item, key) => (language === "zh" ? item[key + "Zh"] : item[key]);
const routeName = (value) =>
  t(value === "direct" ? "medicalDirect" : "medicalGraduate");
const format = (date) => boardDateFormatter(language).format(parseDate(date));
const statusName = (status) =>
  t(
    {
      open: "statusOpen",
      upcoming: "statusUpcoming",
      future: "statusFuture",
      closed: "statusClosed",
      undated: "medicalUndated",
    }[status],
  );

// A programme can have separate rounds or applicant groups. Keep the exact
// window attached to each row, but count the programme only once.
const entries = schools.flatMap((school) =>
  school.programmes.flatMap((programme) => {
    const keywords = searchText(
      [
        school.school,
        school.schoolZh,
        school.name,
        school.nameZh,
        school.country,
        countryLabel(school.country, "zh"),
        programme.name,
        programme.nameZh,
        programme.note,
        programme.noteZh,
      ].join(" "),
    );
    return (programme.windows.length ? programme.windows : [null]).map(
      (record) => ({ school, programme, record, keywords }),
    );
  }),
);

function programmeCount(n) {
  return `${n} ${t(n === 1 ? "oneProgramme" : "programmes")}`;
}

function schoolCount(n) {
  return t(n === 1 ? "businessCountOne" : "businessCount").replace(
    "{count}",
    n,
  );
}

function matches() {
  const terms = searchText(search.value).trim().split(/\s+/);
  return entries
    .filter(
      ({ school, keywords }) =>
        (country.value === "all" || school.country === country.value) &&
        terms.every((term) => keywords.includes(term)),
    )
    .map((item) => ({
      ...item,
      status: item.record ? getApplicationStatus(item.record) : "undated",
    }))
    .filter(
      ({ status }) =>
        dates.value === "all" ||
        dates.value === status ||
        (dates.value === "confirmed" && status !== "undated") ||
        (dates.value === "upcoming" && status === "future"),
    );
}

function sortEntries(a, b) {
  const priority = (item) =>
    item.status === "closed" ? 2 : item.record ? 0 : 1;
  return (
    priority(a) - priority(b) ||
    (a.record ? a.record.closesAt.localeCompare(b.record.closesAt) : 0) ||
    local(a.school, "school").localeCompare(local(b.school, "school"), language)
  );
}

function groupSchools(items) {
  const groups = new Map();
  for (const item of items) {
    const id = item.school.universityId;
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id).push(item);
  }
  return groups;
}

function schoolCell(school, parent) {
  const heading = makeElement(parent ? "h2" : "div");
  heading.append(
    makeLink(
      local(school, parent ? "school" : "name"),
      school.url,
      "school-link",
    ),
    makeElement("span", {
      className: "medical-caption",
      text: countryLabel(school.country, language),
    }),
  );
  return makeCell(t("medicalSchool"), heading);
}

function schoolRow(tbody, items) {
  const { school, record, status } = items[0];
  const id = school.universityId;
  const open = expanded.has(id);
  const row = tbody.insertRow();
  row.dataset.groupKey = id;
  row.dataset.groupState = open ? "expanded" : "collapsed";
  row.className = `window-card-row business-school university-group-parent university-group-parent--${row.dataset.groupState}`;
  const programmes = new Set(items.map((item) => item.programme));
  const { summary, toggle } = makeSchoolGroupSummary(
    programmes.size,
    null,
    open,
    t,
  );
  toggle.addEventListener("click", () => {
    if (open) expanded.delete(id);
    else expanded.add(id);
    render();
    results
      .querySelector(`[data-group-key="${id}"] .university-group-toggle`)
      ?.focus({ preventScroll: true });
  });
  row.addEventListener("click", (event) => {
    if (!event.target.closest("a,button")) toggle.click();
  });
  const routes = new Set([...programmes].map((p) => routeName(p.route)));
  const date = makeElement("div", { text: statusName(status) });
  if (record)
    date.prepend(makeElement("strong", { text: format(record.closesAt) }));
  row.append(
    schoolCell(school, true),
    makeCell(t("programme"), summary),
    makeCell(t("medicalRequirements"), [...routes].join(" · ")),
    makeCell(t("deadline"), date),
    makeCell(
      t("medicalActions"),
      makeLink(t("officialWebsite"), school.url, "source-link"),
    ),
  );
}

function programmeRow(tbody, { school, programme, record, status }) {
  const row = tbody.insertRow();
  row.className =
    "window-card-row business-programme-row medical-programme-row";
  if (!byDeadline) row.classList.add("university-group-child");
  const title = makeElement("div");
  title.append(
    makeLink(local(programme, "name"), programme.url, "program-link"),
    makeElement("span", {
      className: "medical-caption",
      text: routeName(programme.route),
    }),
  );
  const requirements = makeElement("div", { text: local(programme, "note") });
  requirements.append(
    makeLink(
      t("medicalEligibility"),
      programme.eligibilityUrl,
      "medical-evidence",
    ),
  );
  const timing = makeElement("div", { className: "medical-timing" });
  const actions = makeElement("div", { className: "medical-actions" });
  if (record) {
    row.dataset.windowId = record.id;
    const scope = local(record, "scope");
    const round = t(`undergraduateRound-${record.round}`);
    const intake = local(record, "intake");
    const applicant = t(
      record.applicantScope === "international" ? "medicalInt" : "medicalBoth",
    );
    const deadline = t(
      record.round === "equal-consideration"
        ? "undergraduateEqualConsiderationCloses"
        : "undergraduateCloses",
    );
    if (scope !== local(programme, "name")) {
      title.append(makeElement("p", { text: scope }));
    }
    title.append(
      makeElement("span", { className: "medical-caption", text: applicant }),
    );
    timing.append(
      makeElement("strong", { text: statusName(status) }),
      makeElement("span", { text: `${intake} · ${round}` }),
      makeLink(
        `${t("undergraduateOpens")} · ${format(record.opensAt)}`,
        record.openingSourceUrl,
      ),
      makeLink(`${deadline} · ${format(record.closesAt)}`, record.sourceUrl),
    );
    actions.append(
      makeLink(
        t("undergraduateApply"),
        record.applicationUrl,
        "undergraduate-apply",
      ),
      makeCalendarMenu(record, {
        translate: t,
        title: `${local(school, "school")} · ${scope} · ${deadline}`,
        notes: [
          `${intake} · ${round} · ${applicant}`,
          t("undergraduateCalendarTimeNote"),
        ],
      }),
    );
  } else {
    timing.append(makeLink(t("medicalUndated"), programme.eligibilityUrl));
    actions.append(
      makeLink(t("businessProgrammeLink"), programme.url, "source-link"),
    );
  }
  row.append(
    schoolCell(school, false),
    makeCell(t("programme"), title),
    makeCell(t("medicalRequirements"), requirements),
    makeCell(t("medicalDates"), timing),
    makeCell(t("medicalActions"), actions),
  );
}

function renderSection(items, groups, heading) {
  const { section, tbody } = createTrackerTable({
    status: "all",
    heading: { title: heading, description: t("medicalTitle") },
    countLabel: schoolCount(groups.size),
    columns: [
      "medicalSchool",
      "programme",
      "medicalRequirements",
      "medicalDates",
      "medicalActions",
    ].map(t),
    tableClass: "business-table medical-table",
  });
  if (byDeadline) {
    for (const item of items) programmeRow(tbody, item);
  } else {
    for (const group of groups.values()) {
      schoolRow(tbody, group);
      if (expanded.has(group[0].school.universityId))
        for (const item of group) programmeRow(tbody, item);
    }
  }
  results.append(section);
}

function render() {
  const items = matches();
  const byRoute = (value) =>
    value === "all" ? items : items.filter((i) => i.programme.route === value);
  for (const button of document.querySelectorAll("[data-route]")) {
    const value = button.dataset.route;
    const selected = value === route.value;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
    button.firstChild.textContent =
      value === "all" ? t("medicalAll") : routeName(value);
    button.lastChild.textContent = groupSchools(byRoute(value)).size;
  }
  const visible = byRoute(route.value).sort(sortEntries);
  const groups = groupSchools(visible);
  const ids = [...groups.keys()];
  const totals = [
    schoolCount(groups.size),
    programmeCount(new Set(visible.map((i) => i.programme)).size),
    windowCountText(visible.filter((i) => i.record).length, t),
  ];
  document
    .getElementById("medical-count")
    .replaceChildren(
      makeElement("strong", { text: totals[0] }),
      makeElement("span", { text: "·" }),
      makeElement("span", { text: totals.slice(1).join(" · ") }),
    );
  document.getElementById("medical-empty").hidden = visible.length > 0;
  document.getElementById("medical-group-actions").hidden =
    byDeadline || !visible.length;
  expand.disabled = ids.every((id) => expanded.has(id));
  collapse.disabled = ids.every((id) => !expanded.has(id));
  updateBoardControls(
    t,
    groups.size,
    country.value !== "all" || dates.value !== "all",
  );
  modes.forEach((button) =>
    button.setAttribute(
      "aria-pressed",
      String((button.dataset.boardMode === "deadline") === byDeadline),
    ),
  );
  results.replaceChildren();
  if (!visible.length) return;
  if (!byDeadline) return renderSection(visible, groups, t("medicalTitle"));
  for (const [label, subset] of [
    [
      "medicalConfirmed",
      visible.filter((i) => i.record && i.status !== "closed"),
    ],
    ["statusClosed", visible.filter((i) => i.status === "closed")],
    ["medicalUndated", visible.filter((i) => !i.record)],
  ])
    if (subset.length) renderSection(subset, groupSchools(subset), t(label));
}

function updateCountries() {
  const current = country.value;
  const options = [...new Set(schools.map((s) => s.country))].map(
    (value) => new Option(countryLabel(value, language), value),
  );
  options.sort((a, b) => a.text.localeCompare(b.text, language));
  country.replaceChildren(country.options[0], ...options);
  country.value = current;
}

function applyLanguage() {
  translateTracker(language);
  document.title = `${t("medicalTitle")} | GradWindow`;
  languageToggle.textContent = language === "zh" ? "EN" : "中文";
  updateCountries();
  document.getElementById("medical-reviewed").textContent =
    t("medicalChecked") + " · " + format(verifiedAt);
  render();
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeToggle.textContent = theme === "dark" ? "☀" : "☾";
}

updateCountries();
for (const [key, select] of Object.entries(filters)) {
  const value = params.get(key);
  if ([...select.options].some((o) => o.value === value)) select.value = value;
  select.addEventListener("change", () => {
    const url = new URL(location.href);
    if (select.value === "all") url.searchParams.delete(key);
    else url.searchParams.set(key, select.value);
    history.replaceState(history.state, "", url);
    expandMatches();
    render();
  });
}
for (const option of route.options) {
  const button = makeElement("button", { className: "status-tab" });
  button.type = "button";
  button.dataset.route = option.value;
  button.append(makeElement("span"), makeElement("span"));
  button.addEventListener("click", () => {
    route.value = option.value;
    route.dispatchEvent(new Event("change"));
  });
  document.getElementById("medical-routes").append(button);
}
for (const button of modes) {
  button.addEventListener("click", () => {
    byDeadline = button.dataset.boardMode === "deadline";
    const url = new URL(location.href);
    if (byDeadline) url.searchParams.set("group", "deadline");
    else url.searchParams.delete("group");
    history.replaceState(null, "", url);
    render();
  });
}
for (const button of [expand, collapse]) {
  button.addEventListener("click", () => {
    for (const row of results.querySelectorAll("[data-group-key]")) {
      if (button === expand) expanded.add(row.dataset.groupKey);
      else expanded.delete(row.dataset.groupKey);
    }
    render();
    (button === expand ? collapse : expand).focus();
  });
}
bindBoardControls(t);
function expandMatches() {
  expanded.clear();
  if (search.value.trim()) {
    for (const { school } of matches()) expanded.add(school.universityId);
  }
}
bindDirectorySearch(search, () => {
  expandMatches();
  render();
});
languageToggle.addEventListener("click", () => {
  language = language === "zh" ? "en" : "zh";
  localStorage.setItem("gradwindow:language", language);
  applyLanguage();
});
themeToggle.addEventListener("click", () => {
  const theme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("gradwindow:theme", theme);
  applyTheme(theme);
});

applyTheme(
  localStorage.getItem("gradwindow:theme") === "dark" ? "dark" : "light",
);
expandMatches();
applyLanguage();
document.getElementById("medical-filters").hidden = false;
document.getElementById("hero-search-form").hidden = false;
document.getElementById("medical-toolbar").hidden = false;
