(() => {
  const form = document.querySelector(".subject-filters");
  const sections = [...document.querySelectorAll("[data-rounds]")];
  const rows = document.querySelectorAll("[data-rounds] li[data-university]");
  if (!form || !rows.length) return;

  const university = form.elements.namedItem("university");
  const compare = form.elements.namedItem("compare");
  const intake = form.elements.namedItem("intake");
  const applicant = form.elements.namedItem("applicant");
  const result = form.querySelector("output");
  const choose = document.createElement("button");
  choose.type = "button";
  choose.className = "choose-comparison";
  choose.textContent = "Compare with another university";

  function targetRound() {
    const target = document.querySelector("li.subject-entry:target");
    return target && target.hasAttribute("data-university") ? target : null;
  }

  function schoolSummary(field, matches) {
    const school = field.selectedOptions[0].textContent;
    const summary = document.createElement(matches.length ? "a" : "span");
    if (matches.length) summary.href = "#" + matches[0].id;
    summary.textContent = school + " (" + matches.length + ")";
    return summary;
  }

  function update() {
    if (!university.value || compare.value === university.value)
      compare.value = "";
    compare.closest("label").hidden = !university.value;
    for (const option of compare.options) {
      option.disabled = !!option.value && option.value === university.value;
    }
    const first = [];
    const second = [];
    let total = 0;
    for (const section of sections) {
      let count = 0;
      for (const row of section.querySelectorAll("li[data-university]")) {
        const data = row.dataset;
        // "all" is an explicit category, distinct from leaving the filter empty.
        const matches =
          (!university.value ||
            university.value === data.university ||
            compare.value === data.university) &&
          (!intake.value || intake.value === data.intake) &&
          (!applicant.value ||
            data.applicants.split(" ").includes(applicant.value));
        row.hidden = !matches;
        if (!row.hidden) {
          count++;
          if (compare.value) {
            (data.university === university.value ? first : second).push(row);
          }
        }
      }
      section.hidden = !count;
      section.querySelector("h2 span").textContent = String(count);
      total += count;
    }
    result.textContent = total
      ? `Showing ${total} of ${rows.length} windows`
      : "No matching windows. Change a filter or clear all filters.";
    if (compare.value) {
      result.append(
        document.createElement("br"),
        schoolSummary(university, first),
        " · ",
        schoolSummary(compare, second),
      );
    }
    const target = targetRound();
    if (target && !target.hidden && !compare.value && !university.value) {
      target.querySelector("small").append(choose);
    } else {
      choose.remove();
    }
  }

  // A bookmarked round may be hidden by restored filters or a prior search.
  function restoreTarget() {
    update();
    const target = targetRound();
    if (target?.hidden) {
      university.value = compare.value = intake.value = applicant.value = "";
      update();
      target.scrollIntoView();
    }
  }

  choose.addEventListener("click", () => {
    university.value = choose.closest("li").dataset.university;
    update();
    form.scrollIntoView({ block: "center" });
    compare.focus({ preventScroll: true });
  });
  form.addEventListener("change", update);
  form.addEventListener("reset", () => requestAnimationFrame(update));
  window.addEventListener("hashchange", restoreTarget);
  window.addEventListener("pageshow", restoreTarget);
  update();
  form.hidden = false;
})();
