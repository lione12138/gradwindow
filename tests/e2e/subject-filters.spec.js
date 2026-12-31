import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

test.beforeEach(async ({ page }) => {
  await page.goto("/subjects/");
  const topics = page.locator(".landing-card h3 a");
  test.skip(
    !(await topics.count()),
    "No subjects meet the publication threshold",
  );
  const preferred = topics.and(page.locator('a[href="./data-science/"]'));
  const topic = (await preferred.count()) ? preferred : topics.first();
  await topic.click();
});

test("subject filters match the exact group, school and intake locally", async ({
  page,
}) => {
  const form = page.locator("form.subject-filters");
  await expect(form).toBeVisible();
  const rows = page.locator(".month-deadlines li[data-university]");
  const records = await rows.evaluateAll((nodes) =>
    nodes.map((row) => ({
      university: row.dataset.university,
      programme: row.dataset.programme,
      id: row.id,
      kind: row.closest("section").dataset.rounds,
      intake: row.dataset.intake,
      groups: row.dataset.applicants.split(" "),
      link: row.querySelector('a[href*="#window-"]').href,
    })),
  );
  const visible = page.locator(
    '.month-deadlines li:visible a[href*="#window-"]',
  );
  async function check(expected) {
    await expect(visible).toHaveCount(expected.length);
    expect(
      await visible.evaluateAll((links) => links.map((link) => link.href)),
    ).toEqual(expected.map((r) => r.link));
    const summary = page.locator(".subject-highlights");
    const counts = page.locator(".subject-counts");
    if (!expected.length) {
      await expect(summary).toBeHidden();
      await expect(counts).toBeHidden();
      return;
    }
    const courses = new Set(
      expected.map((r) => JSON.stringify([r.university, r.programme])),
    );
    await expect(counts).toBeVisible();
    await expect(counts).toContainText(`${courses.size} programme`);
    await expect(counts).toContainText(`${expected.length} verified window`);
    for (const kind of ["deadline", "opening"]) {
      const first = expected.find((r) => r.kind === kind);
      const next = summary.locator(`[data-next="${kind}"]`);
      if (!first) {
        await expect(next).toBeHidden();
        continue;
      }
      await expect(next).toBeVisible();
      await expect(next.locator("a")).toHaveAttribute("href", "#" + first.id);
      const row = page.locator(`li[id="${first.id}"]`);
      const date = row.locator(
        kind === "deadline"
          ? ".subject-dates b time"
          : ".subject-dates span time",
      );
      await expect(next.locator("time")).toHaveText(await date.innerText());
      const course = row.locator(".subject-programme");
      for (const [tag, source] of [
        ["a", "a"],
        ["span", "strong"],
      ]) {
        await expect(next.locator(tag)).toHaveText(
          await course.locator(source).innerText(),
        );
      }
      const requirement = await row.getAttribute("data-requirement");
      await expect(next.locator("small")).toHaveText(
        (await course.locator("span").innerText()) +
          (requirement ? ` · Requirement: ${requirement}` : ""),
      );
    }
  }

  const requests = [];
  page.on("request", (request) => {
    if (["fetch", "xhr", "document"].includes(request.resourceType()))
      requests.push(request.url());
  });
  const groups = records.flatMap((r) => r.groups);
  const distinctIntake = records[0].intake;
  const intakes = form.locator('[name="intake"]');
  await intakes.selectOption(distinctIntake);
  await check(records.filter((r) => r.intake === distinctIntake));
  await intakes.selectOption("");
  const group = groups.find((g) => g !== "all") || groups[0];
  await form.locator('[name="applicant"]').selectOption(group);
  const matches = records.filter((r) => r.groups.includes(group));
  await check(matches);
  const { university, intake } = matches[0];
  await form.locator('[name="university"]').selectOption(university);
  await intakes.selectOption(intake);
  const exact = matches.filter(
    (r) => r.university === university && r.intake === intake,
  );
  await check(exact);
  for (const section of await page
    .locator("section[data-rounds]:visible")
    .all()) {
    const count = await section.locator("li:visible").count();
    expect(count).toBeGreaterThan(0);
    await expect(section.locator("h2 span")).toHaveText(String(count));
  }

  const eligible = records.filter(
    (r) => r.university === university && r.intake === intake,
  );
  const other = groups.find((g) => !eligible.some((r) => r.groups.includes(g)));
  if (other) {
    await form.locator('[name="applicant"]').selectOption(other);
    await check([]);
    await expect(page.locator("output[aria-live]")).toHaveText(/no |0 /i);
  }
  await form.locator('button[type="reset"]').click();
  await check(records);
  for (const select of await form.locator("select").all())
    await expect(select).toHaveValue("");
  expect(requests).toEqual([]);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("the full subject list still links to the original rounds", async ({
    page,
  }) => {
    await expect(page.locator("form.subject-filters")).toBeHidden();
    const highlights = page.locator(".subject-highlights a");
    await expect(highlights.first()).toBeVisible();
    await highlights.first().click();
    await expect(page.locator("li.subject-entry:target")).toBeInViewport();
    const rows = page.locator(".month-deadlines li");
    const total = await rows.count();
    expect(total).toBeGreaterThan(0);
    await expect(rows.locator('a[href*="#window-"]:visible')).toHaveCount(
      total,
    );
    await expect(
      rows.locator('a:text-is("Official source"):visible'),
    ).toHaveCount(total);
  });
});
