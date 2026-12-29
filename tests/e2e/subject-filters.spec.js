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
