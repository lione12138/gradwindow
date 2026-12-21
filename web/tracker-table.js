import { makeElement, makeLink } from "./dom.js";
import { countryLabel, schoolLabels } from "./localization.js";

const SCHOOLS_PER_PAGE = 20;
const dateFormatters = new Map();

export function boardDateFormatter(language) {
  const locale = language === "zh" ? "zh-CN" : "en-GB";
  if (!dateFormatters.has(locale)) {
    dateFormatters.set(
      locale,
      new Intl.DateTimeFormat(locale, {
        year: "numeric",
        month: "short",
        day: "numeric",
        timeZone: "UTC",
      }),
    );
  }
  return dateFormatters.get(locale);
}

export function universityCountText(count, t) {
  return t(count === 1 ? "oneUniversity" : "universityCount").replace(
    "{count}",
    count,
  );
}

export function windowCountText(count, t) {
  return `${count} ${t(count === 1 ? "oneWindow" : "windows")}`;
}

export function bindDirectorySearch(input, onInput) {
  input.value = new URL(location.href).searchParams.get("q") || "";
  input.addEventListener("input", () => {
    const url = new URL(location.href);
    const query = input.value.trim();
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    history.replaceState(history.state, "", url);
    onInput();
  });
}

export function appendDeadlineDivider(tbody, value, label) {
  const divider = tbody.insertRow();
  divider.className = "deadline-divider";
  divider.dataset.deadline = value;
  const heading = document.createElement("th");
  heading.colSpan = 8;
  const time = makeElement("time", { text: label });
  time.dateTime = value;
  heading.append(time);
  divider.append(heading);
}

export function updateBoardControls(t, count, hasFilters = false) {
  const toolbar = document.querySelector(".quick-filter-panel .toolbar");
  const button = document.getElementById("mobile-filter-toggle");
  const expanded = toolbar.classList.contains("mobile-filters-open");
  button.toggleAttribute("data-filtered", hasFilters);
  button.setAttribute("aria-expanded", String(expanded));
  button.classList.toggle("active", expanded || hasFilters);
  document.getElementById("mobile-filter-toggle-label").textContent = t(
    expanded ? "hideFilters" : "showFilters",
  );
  document.getElementById("mobile-filter-apply").textContent = t(
    Number(count) === 1 ? "showOneUniversity" : "showUniversities",
  ).replace("{count}", count);
}

export function bindBoardControls(t, onSearch) {
  const toolbar = document.querySelector(".quick-filter-panel .toolbar");
  const toggle = document.getElementById("mobile-filter-toggle");
  const results = document.querySelector(".application-groups");
  const scrollTo = (target) => {
    target.scrollIntoView({
      block: "start",
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  };
  function setOpen(open) {
    toolbar.classList.toggle("mobile-filters-open", open);
    toggle.classList.toggle(
      "active",
      open || toggle.hasAttribute("data-filtered"),
    );
    toggle.setAttribute("aria-expanded", String(open));
    document.getElementById("mobile-filter-toggle-label").textContent = t(
      open ? "hideFilters" : "showFilters",
    );
    if (!open) toggle.focus({ preventScroll: true });
  }
  toggle.addEventListener("click", () => {
    setOpen(!toolbar.classList.contains("mobile-filters-open"));
  });
  toolbar.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      toolbar.classList.contains("mobile-filters-open")
    ) {
      setOpen(false);
    }
  });
  document
    .getElementById("mobile-filter-apply")
    .addEventListener("click", () => {
      setOpen(false);
      scrollTo(results);
    });
  document
    .getElementById("hero-search-form")
    .addEventListener("submit", async (event) => {
      event.preventDefault();
      if (onSearch && (await onSearch()) === false) return;
      scrollTo(document.getElementById("application-board"));
    });
}

export function paginateSchools(items, requestedPage = 1) {
  const total = items.length;
  const totalPages = Math.max(1, Math.ceil(total / SCHOOLS_PER_PAGE));
  const page = Math.min(Math.max(requestedPage, 1), totalPages);
  const startIndex = (page - 1) * SCHOOLS_PER_PAGE;
  return {
    items: items.slice(startIndex, startIndex + SCHOOLS_PER_PAGE),
    start: total ? startIndex + 1 : 0,
    end: Math.min(startIndex + SCHOOLS_PER_PAGE, total),
    total,
    page,
    totalPages,
  };
}

export function createSchoolPagination(pagination, t, onPageChange) {
  const { start, end, total, page, totalPages } = pagination;
  if (totalPages <= 1) return document.createDocumentFragment();
  const wrapper = makeElement("div", { className: "table-pagination" });
  const label = makeElement("span", {
    className: "pagination-summary",
    text: `${start}-${end} / ${total}`,
  });
  const previous = makeElement("button", {
    className: "pagination-button",
    text: "‹",
    title: t("paginationPrevious"),
  });
  const next = makeElement("button", {
    className: "pagination-button",
    text: "›",
    title: t("paginationNext"),
  });
  previous.type = "button";
  next.type = "button";
  previous.setAttribute("aria-label", previous.title);
  next.setAttribute("aria-label", next.title);
  previous.disabled = page <= 1;
  next.disabled = page >= totalPages;
  previous.addEventListener("click", () => onPageChange(page - 1));
  next.addEventListener("click", () => onPageChange(page + 1));
  wrapper.append(label, previous, next);
  return wrapper;
}

export function makeCell(label, ...children) {
  const cell = document.createElement("td");
  cell.dataset.label = label;
  cell.append(...children.filter(Boolean));
  return cell;
}

export function formatRank(rankDisplay) {
  return String(rankDisplay).startsWith("=") ? rankDisplay : `#${rankDisplay}`;
}

export function makeSchoolDisplay(record, language) {
  const school = document.createDocumentFragment();
  const labels = schoolLabels(record, language);
  const country = countryLabel(record.country, language);
  school.append(makeLink(labels.primary, record.applicationUrl, "school-link"));
  if (country) {
    school.append(
      makeElement("span", {
        className: "school-country-inline",
        text: `(${country})`,
      }),
    );
  }
  school.append(
    makeElement("span", {
      className: "school-meta",
      text: [labels.secondary, country].filter(Boolean).join(" · "),
    }),
  );
  return school;
}

export function makeSchoolGroupSummary(
  programmeCount,
  windowCount,
  expanded,
  t,
) {
  const summary = makeElement("div", { className: "school-group-summary" });
  const heading = makeElement("div", {
    className: "school-group-summary-heading",
  });
  heading.append(
    makeElement("span", {
      className: "school-group-kicker",
      text: t("schoolWindowGroup"),
    }),
    makeElement("span", {
      className: "school-group-state",
      text: t(expanded ? "schoolGroupExpanded" : "schoolGroupCollapsed"),
    }),
  );
  const programmes =
    programmeCount == null
      ? windowCountText(windowCount, t)
      : `${programmeCount} ${t(programmeCount === 1 ? "oneProgramme" : "programmes")}`;
  const counts = makeElement("div", { className: "school-group-counts" });
  counts.append(
    makeElement("strong", {
      className: "school-group-programme-count",
      text: programmes,
    }),
    makeElement("span", {
      className: "school-group-window-count",
      text: windowCountText(windowCount, t),
    }),
  );
  const label = expanded
    ? t("collapseSchoolWindows")
    : `${t("expandSchoolWindows")} ${programmes}`;
  const toggle = makeElement("button", {
    className: "window-group-toggle university-group-toggle",
    title: label,
  });
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", String(expanded));
  const chevron = makeElement("span", {
    className: "school-group-chevron",
    text: "›",
  });
  chevron.setAttribute("aria-hidden", "true");
  toggle.append(makeElement("span", { text: label }), chevron);
  if (windowCount != null && programmeCount != null)
    summary.append(heading, counts);
  summary.append(toggle);
  return { summary, toggle };
}

export function createTrackerTable({
  status,
  heading,
  countLabel,
  columns,
  tableClass = "",
  sort,
  onSort,
}) {
  const section = makeElement("section", { className: "application-group" });
  section.dataset.status = status;
  const groupHeading = makeElement("div", { className: "group-heading" });
  const title = makeElement("h3");
  title.append(
    makeElement("span", { className: `status-indicator ${status}` }),
    document.createTextNode(heading.title),
  );
  groupHeading.append(
    title,
    makeElement("p", { text: `${heading.description} · ${countLabel}` }),
  );

  const wrapper = makeElement("div", { className: "table-wrap" });
  const table = makeElement("table", {
    className: `application-table ${tableClass}`.trim(),
  });
  const headRow = table.createTHead().insertRow();
  columns.forEach((column) => {
    const th = document.createElement("th");
    th.scope = "col";
    if (typeof column === "object" && column.sort) {
      const active = sort === column.sort;
      const button = makeElement("button", {
        className: `table-sort-button${active ? " active" : ""}`,
      });
      th.setAttribute("aria-sort", active ? "ascending" : "none");
      button.type = "button";
      button.dataset.sort = column.sort;
      button.append(
        makeElement("span", { text: column.label }),
        makeElement("span", {
          className: "sort-indicator",
          text: active ? "↑" : "↕",
        }),
      );
      button.addEventListener("click", () => onSort(column.sort));
      th.append(button);
    } else {
      th.textContent = typeof column === "object" ? column.label : column;
    }
    headRow.append(th);
  });
  const tbody = table.createTBody();
  wrapper.append(table);
  section.append(groupHeading, wrapper);
  return { section, tbody };
}
