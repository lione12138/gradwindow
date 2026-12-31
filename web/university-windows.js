const form = document.querySelector(".window-finder");
const search = form.querySelector("input");
const status = form.querySelector("#filter-window-status");
const source = form.querySelector("#filter-window-source");
const result = form.querySelector("output");
const labels = {
  official: "verified",
  recurring: "recurring",
  predicted: "estimated",
  "deadline-only": "deadline only",
};

function normalize(value) {
  return value
    .normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .trim();
}

// Cache only the scope title. Source links, conditions and applicant text
// can mention other programmes and must not broaden a programme search.
let total = 0;
const sections = [...document.querySelectorAll("[data-windows]")].map(
  (section) => ({
    section,
    groups: [...section.querySelectorAll(".window-rounds")].map((list) => {
      const group = list.parentElement;
      const name = normalize(group.querySelector("strong").textContent);
      const rounds = [...list.children];
      total += rounds.length;
      return { group, name, rounds, status: "", count: rounds.length };
    }),
  }),
);

function update() {
  const words = normalize(search.value).split(/\s+/);
  const filter = status.value;
  const kind = source.value;
  const counts = [];
  let count = 0;
  for (const { section, groups } of sections) {
    const basis = section.dataset.windows;
    if (kind && kind !== basis) {
      section.hidden = true;
      continue;
    }
    const before = count;
    for (const entry of groups) {
      const { group, name, rounds } = entry;
      // Text filters apply to whole programmes. Update individual rounds
      // only when a matching programme needs a different status filter.
      if (!words.every((word) => name.includes(word))) {
        if (!group.hidden) group.hidden = true;
        continue;
      }
      if (filter !== entry.status) {
        entry.status = filter;
        entry.count = 0;
        for (const row of rounds) {
          const show = !filter || row.dataset.status === filter;
          if (row.hidden === show) row.hidden = !show;
          if (show) entry.count++;
        }
      }
      count += entry.count;
      const hideGroup = entry.count === 0;
      if (group.hidden !== hideGroup) group.hidden = hideGroup;
    }
    section.hidden = count === before;
    if (count > before) counts.push(`${count - before} ${labels[basis]}`);
  }
  if (count) {
    result.textContent = [
      `Showing ${count} of ${total} rounds`,
      ...counts,
    ].join(" · ");
  } else if (kind === "deadline-only" && filter && filter !== "unknown") {
    result.textContent =
      "No matching rounds. These deadlines have no confirmed opening date. Clear the status filter.";
  } else {
    result.textContent =
      "No matching rounds. Change the search or clear the filters.";
  }
}

function reveal(hash) {
  if (!hash.startsWith("#window-")) return;
  const row = document.getElementById(hash.slice(1));
  if (!row?.closest("[hidden]")) return;
  search.value = "";
  status.value = "";
  source.value = "";
  update();
  row.scrollIntoView();
}

form.addEventListener("submit", (event) => event.preventDefault());
form.addEventListener("reset", () => {
  requestAnimationFrame(update);
  search.focus();
});
search.addEventListener("input", update);
status.addEventListener("change", update);
source.addEventListener("change", update);
// Activating the current fragment again does not trigger hashchange.
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#window-"]');
  if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey)
    reveal(link.hash);
});
window.addEventListener("hashchange", () => reveal(location.hash));
window.addEventListener("pageshow", () => {
  update();
  reveal(location.hash);
});
form.hidden = false;
update();
