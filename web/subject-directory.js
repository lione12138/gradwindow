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

const form = document.querySelector(".subject-search");
const search = form.querySelector("input");
const result = form.querySelector("output");
const navigation = document.querySelector(".subject-areas");
const areas = [...document.querySelectorAll("section[data-area]")].map(
  (section) => ({
    section,
    link: navigation.querySelector('a[href="#' + section.id + '"]'),
    subjects: [...section.querySelectorAll(".landing-card")].map((card) => ({
      card,
      name: card.querySelector("h3 a").textContent.toLowerCase(),
    })),
  }),
);

function update() {
  const query = search.value.trim().toLowerCase().replace(/\s+/g, " ");
  const words = (aliases.get(query) || query).split(" ");
  let total = 0;
  for (const { section, link, subjects } of areas) {
    const before = total;
    for (const { card, name } of subjects) {
      card.hidden = !words.every((word) => name.includes(word));
      if (!card.hidden) total++;
    }
    section.hidden = link.hidden = total === before;
  }
  navigation.hidden = !total;
  result.textContent = total
    ? total + (total === 1 ? " subject" : " subjects")
    : "No matching subjects. Try a shorter name or clear the search.";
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
