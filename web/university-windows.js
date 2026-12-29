const form = document.querySelector(".window-finder");
const search = form.querySelector("input");
const status = form.querySelector("select");
const result = form.querySelector("output");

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
      return { group, name, rounds };
    }),
  }),
);

function update() {
  const words = normalize(search.value).split(/\s+/);
  const filter = status.value;
  let count = 0;
  for (const { section, groups } of sections) {
    const before = count;
    for (const { group, name, rounds } of groups) {
      const matches = words.every((word) => name.includes(word));
      let visible = false;
      for (const row of rounds) {
        const show = matches && (!filter || row.dataset.status === filter);
        if (row.hidden === show) row.hidden = !show;
        if (show) {
          visible = true;
          count++;
        }
      }
      if (group.hidden === visible) group.hidden = !visible;
    }
    section.hidden = count === before;
  }
  result.textContent = count
    ? "Showing " + count + " of " + total + " windows"
    : "No matching windows. Change the search or clear the filters.";
}

function reveal(hash) {
  if (!hash.startsWith("#window-")) return;
  const row = document.getElementById(hash.slice(1));
  if (!row?.hidden) return;
  search.value = "";
  status.value = "";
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
