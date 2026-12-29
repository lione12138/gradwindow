// Search aliases are for navigation only. Programme matching stays in Python.
const aliases = new Map([
  ["ai", "artificial intelligence"],
  ["cs", "computer science"],
  ["ds", "data science"],
  ["cyber security", "cybersecurity"],
  ["fintech", "financial technology"],
  ["hrm", "human resource management"],
  ["tesol", "teaching english to speakers of other languages"],
]);
const countries = new Map([
  ["uk", "united kingdom"],
  ["us", "united states"],
  ["usa", "united states"],
]);

const form = document.querySelector(".subject-search");
const schools = form.classList.contains("season-search");
const search = form.querySelector("input");
const result = form.querySelector("output");
const navigation = document.querySelector(".subject-areas");
function normalize(text) {
  return text
    .normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");
}

const areas = [
  ...document.querySelectorAll("section[data-area], section[data-season]"),
].map((section) => ({
  section,
  link: navigation.querySelector('a[href="#' + section.id + '"]'),
  entries: [...section.querySelectorAll(".landing-card")].map((card) => ({
    card,
    name: normalize(
      [
        card.querySelector("h3 a").textContent,
        card.querySelector(".school-country")?.textContent,
        card.dataset.alternate,
      ].join(" "),
    ),
  })),
}));

function update() {
  const query = normalize(search.value);
  const words = ((schools ? countries : aliases).get(query) || query).split(
    " ",
  );
  let total = 0;
  for (const { section, link, entries } of areas) {
    const before = total;
    for (const { card, name } of entries) {
      card.hidden = !words.every((word) => name.includes(word));
      if (!card.hidden) total++;
    }
    section.hidden = link.hidden = total === before;
  }
  navigation.hidden = !total;
  const [one, many] = schools
    ? ["university", "universities"]
    : ["subject", "subjects"];
  result.textContent = total
    ? total + " " + (total === 1 ? one : many)
    : "No matching " + many + ". Try a shorter name or clear the search.";
}

form.addEventListener("submit", (event) => event.preventDefault());
form.addEventListener("reset", () => {
  requestAnimationFrame(update);
  search.focus();
});
search.addEventListener("input", update);
window.addEventListener("pageshow", update);
update();
form.hidden = false;
