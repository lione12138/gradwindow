import { makeElement, makeLink } from "./dom.js";
import { translate } from "./i18n.js";
import {
  bindBoardControls,
  bindDirectorySearch,
  createTrackerTable,
  makeCell,
  makeSchoolGroupSummary,
  updateBoardControls,
} from "./tracker-table.js";

const search = document.getElementById("business-search");
const region = document.getElementById("business-region");
const level = document.getElementById("business-level");
const count = document.getElementById("business-count");
const empty = document.getElementById("business-empty");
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

function bilingualText(node) {
  return searchText(`${node.dataset.en} ${node.dataset.zh}`);
}

const results = document.getElementById("business-results");
const expand = document.getElementById("business-expand");
const collapse = document.getElementById("business-collapse");
const modes = document.querySelectorAll("[data-board-mode]");
const levelButtons = new Map();
const expanded = new Set();
let byDegree = new URL(location.href).searchParams.get("group") === "degree";

// Use the pre-rendered, bilingual catalogue as the source of truth. The
// programme links remain accessible even when JavaScript is unavailable.
const schools = [...results.querySelectorAll(".business-school")].map(
  (element, index) => {
    const link = element.querySelector("h2 a");
    const location = element.querySelector(".business-school-location");
    return {
      id: String(index),
      link,
      location,
      region: element.dataset.region,
      keywords: [
        bilingualText(link),
        bilingualText(location),
        element.dataset.region === "paris" ? "paris 巴黎" : "",
      ].join(" "),
      programmes: [...element.querySelectorAll("[data-level]")].map((row) => ({
        link: row.querySelector("a"),
        level: row.dataset.level,
      })),
    };
  },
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

function schoolRow(tbody, school, programmes, programme) {
  const row = tbody.insertRow();
  const heading = makeElement(programme ? "span" : "h2");
  heading.append(
    makeLink(school.link.dataset[language], school.link.href, "school-link"),
  );
  let content;
  if (programme) {
    row.className = "window-card-row business-programme-row";
    if (!byDegree) row.classList.add("university-group-child");
    content = makeLink(
      programme.link.dataset[language],
      programme.link.href,
      "program-link",
    );
  } else {
    const open = expanded.has(school.id);
    row.className = `window-card-row business-school university-group-parent university-group-parent--${open ? "expanded" : "collapsed"}`;
    row.dataset.groupKey = school.id;
    row.dataset.groupState = open ? "expanded" : "collapsed";
    const { summary, toggle } = makeSchoolGroupSummary(
      programmes.length,
      null,
      open,
      t,
    );
    content = summary;
    toggle.addEventListener("click", () => {
      if (open) expanded.delete(school.id);
      else expanded.add(school.id);
      render();
      results
        .querySelector(
          `[data-group-key="${school.id}"] .university-group-toggle`,
        )
        ?.focus({ preventScroll: true });
    });
    row.addEventListener("click", (event) => {
      if (!event.target.closest("a,button")) toggle.click();
    });
  }
  const degrees = new Set(
    (programme ? [programme] : programmes).map((item) =>
      t(`businessLevel-${item.level}`),
    ),
  );
  row.append(
    makeCell(t("businessSchool"), heading),
    makeCell(t("programme"), content),
    makeCell(t("businessLocation"), school.location.dataset[language]),
    makeCell(t("businessDegree"), [...degrees].join(" · ")),
    makeCell(
      t("dataSource"),
      makeLink(
        t(programme ? "businessProgrammeLink" : "officialWebsite"),
        (programme || school).link.href,
        "source-link",
      ),
    ),
  );
}

function renderSection(groups, degree) {
  const { section, tbody } = createTrackerTable({
    status: degree || "all",
    heading: {
      title: degree ? t(`businessLevel-${degree}`) : t("businessOfficial"),
      description: t("businessTitle"),
    },
    countLabel: schoolCount(groups.length),
    columns: [
      "businessSchool",
      "programme",
      "businessLocation",
      "businessDegree",
      "dataSource",
    ].map(t),
    tableClass: "business-table",
  });
  for (const { school, programmes } of groups) {
    if (!degree) schoolRow(tbody, school, programmes);
    if (degree || expanded.has(school.id)) {
      for (const item of programmes) schoolRow(tbody, school, programmes, item);
    }
  }
  results.append(section);
}

function matchingGroups() {
  const terms = searchText(search.value).trim().split(/\s+/);
  const groups = [];
  for (const school of schools) {
    if (
      region.value !== "all" &&
      region.value !== school.region &&
      !(region.value === "france" && school.region === "paris")
    )
      continue;
    const programmes = school.programmes.filter((item) => {
      const keywords = `${school.keywords} ${bilingualText(item.link)}`;
      return terms.every((term) => keywords.includes(term));
    });
    if (programmes.length) groups.push({ school, programmes });
  }
  return groups;
}

function byLevel(groups, value) {
  if (value === "all") return groups;
  return groups
    .map(({ school, programmes }) => ({
      school,
      programmes: programmes.filter((item) => item.level === value),
    }))
    .filter(({ programmes }) => programmes.length);
}

function render() {
  const groups = matchingGroups();
  const visible = byLevel(groups, level.value);
  for (const [value, button] of levelButtons) {
    const selected = level.value === value;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-pressed", String(selected));
    button.firstChild.textContent = t(
      value === "all" ? "businessAllDegrees" : `businessLevel-${value}`,
    );
    button.lastChild.textContent = byLevel(groups, value).length;
  }
  const total = visible.reduce(
    (sum, group) => sum + group.programmes.length,
    0,
  );
  count.replaceChildren(
    makeElement("strong", { text: schoolCount(visible.length) }),
    makeElement("span", { text: "·" }),
    makeElement("span", { text: programmeCount(total) }),
  );
  empty.hidden = visible.length > 0;
  document.getElementById("business-group-actions").hidden =
    byDegree || !visible.length;
  document.querySelector(".degree-label").hidden = !visible.length;
  expand.disabled = visible.every(({ school }) => expanded.has(school.id));
  collapse.disabled = visible.every(({ school }) => !expanded.has(school.id));
  updateBoardControls(t, visible.length, region.value !== "all");
  modes.forEach((button) =>
    button.setAttribute(
      "aria-pressed",
      String((button.dataset.boardMode === "degree") === byDegree),
    ),
  );
  results.replaceChildren();
  if (!visible.length) return;
  if (!byDegree) {
    renderSection(visible);
    return;
  }
  for (const key of levelButtons.keys()) {
    if (key === "all") continue;
    const matches = byLevel(visible, key);
    if (matches.length) renderSection(matches, key);
  }
}

function applyLanguage() {
  document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
  document.title = `${t("businessTitle")} | GradWindow`;
  languageToggle.textContent = language === "zh" ? "EN" : "中文";
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((node) => {
    node.setAttribute("aria-label", t(node.dataset.i18nAriaLabel));
  });
  search.placeholder = t("programmeSearch");
  render();
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeToggle.textContent = theme === "dark" ? "☀" : "☾";
}

for (const option of level.options) {
  const button = makeElement("button", { className: "status-tab" });
  button.type = "button";
  button.dataset.level = option.value;
  button.append(makeElement("span"), makeElement("span"));
  button.addEventListener("click", () => {
    level.value = option.value;
    render();
  });
  document.getElementById("business-status").append(button);
  levelButtons.set(option.value, button);
}
for (const button of modes) {
  button.addEventListener("click", () => {
    byDegree = button.dataset.boardMode === "degree";
    const url = new URL(location.href);
    if (byDegree) url.searchParams.set("group", "degree");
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
    for (const { school } of matchingGroups()) expanded.add(school.id);
  }
}
bindDirectorySearch(search, () => {
  expandMatches();
  render();
});
region.addEventListener("change", render);
level.addEventListener("change", render);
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
document.getElementById("business-filters").hidden = false;
document.getElementById("hero-search-form").hidden = false;
document.getElementById("business-toolbar").hidden = false;
