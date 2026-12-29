(() => {
  const form = document.querySelector(".subject-filters");
  const sections = [...document.querySelectorAll("[data-rounds]")];
  const rows = document.querySelectorAll("[data-rounds] li[data-university]");
  if (!form || !rows.length) return;

  const university = form.elements.namedItem("university");
  const intake = form.elements.namedItem("intake");
  const applicant = form.elements.namedItem("applicant");
  const result = form.querySelector("output");

  function update() {
    let total = 0;
    for (const section of sections) {
      let count = 0;
      for (const row of section.querySelectorAll("li[data-university]")) {
        const data = row.dataset;
        // "all" is an explicit category, distinct from leaving the filter empty.
        const matches =
          (!university.value || university.value === data.university) &&
          (!intake.value || intake.value === data.intake) &&
          (!applicant.value ||
            data.applicants.split(" ").includes(applicant.value));
        row.hidden = !matches;
        if (!row.hidden) count++;
      }
      section.hidden = !count;
      section.querySelector("h2 span").textContent = String(count);
      total += count;
    }
    result.textContent = total
      ? `Showing ${total} of ${rows.length} windows`
      : "No matching windows. Change a filter or clear all filters.";
  }

  form.addEventListener("change", update);
  form.addEventListener("reset", () => requestAnimationFrame(update));
  window.addEventListener("pageshow", update);
  update();
  form.hidden = false;
})();
