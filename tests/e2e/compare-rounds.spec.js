import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

const rounds = '[data-rounds] li[id^="round-"]';

test.beforeEach(async ({ page }) => {
  await page.goto("/subjects/");
  const topics = page.locator(".landing-card h3 a");
  test.skip(!(await topics.count()), "No active subject comparisons");
  const preferred = topics.and(page.locator('a[href="./data-science/"]'));
  await ((await preferred.count()) ? preferred : topics.first()).click();
});

async function roundTrip(page) {
  const subject = page.url();
  const row = page.locator(rounds).first();
  const id = await row.getAttribute("id");
  const university = await row.getAttribute("data-university");
  const windowId = id.replace(/^round-/, "window-");
  await row.locator('a[href*="#window-"]').click();
  await expect(page).toHaveURL(`/university/${university}/#${windowId}`);
  const target = page.locator('[data-windows="official"] li:target');
  await expect(target).toHaveAttribute("id", windowId);
  await expect(target).toBeInViewport();
  await target.locator("a.compare-round").click();
  await expect(page).toHaveURL(subject + "#" + id);
  await expect(page.locator(rounds + ":target")).toBeInViewport();
}

test("the university comparison returns to the same subject round", async ({
  page,
}) => {
  await roundTrip(page);
  const target = page.locator(rounds + ":target");
  const id = await target.getAttribute("data-university");
  await target.locator(".choose-comparison").click();
  await expect(page.locator('select[name="university"]')).toHaveValue(id);
  await expect(page.locator('select[name="compare"]')).toBeFocused();
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });
  test("round links work in both directions", async ({ page }) => {
    await roundTrip(page);
  });
});

test("two schools share exact filters and a hidden round can be reopened", async ({
  page,
}) => {
  const form = page.locator("form.subject-filters");
  const school = form.locator('select[name="university"]');
  const compare = form.locator('select[name="compare"]');
  const records = await page
    .locator(rounds)
    .evaluateAll((nodes) =>
      nodes.map((row) => ({ id: row.id, ...row.dataset })),
    );
  const [first, second, third] = [...new Set(records.map((r) => r.university))];
  const pair = records.filter((r) => [first, second].includes(r.university));
  const visible = page.locator(rounds + ":visible");
  async function check(expected) {
    await expect(visible).toHaveCount(expected.length);
    expect(await visible.evaluateAll((rows) => rows.map((r) => r.id))).toEqual(
      expected.map((r) => r.id),
    );
  }

  await expect(form).toBeVisible();
  await expect(compare).toBeHidden();
  await school.selectOption(first);
  await expect(compare).toBeVisible();
  await expect(compare).toHaveValue("");
  await expect(compare.locator(`option[value="${first}"]`)).toHaveJSProperty(
    "disabled",
    true,
  );
  await check(pair.filter((r) => r.university === first));
  await compare.selectOption(second);
  await check(pair);
  await expect(form.locator("output a")).toHaveCount(2);
  await form.locator("output a").last().click();
  await expect(page.locator(rounds + ":target")).toHaveAttribute(
    "data-university",
    second,
  );
  const { intake, applicants } = pair.find((r) => r.university === second);
  const group = applicants.split(" ")[0];
  await form.locator('[name="intake"]').selectOption(intake);
  await form.locator('[name="applicant"]').selectOption(group);
  await check(
    pair.filter(
      (r) => r.intake === intake && r.applicants.split(" ").includes(group),
    ),
  );
  await form.locator('button[type="reset"]').click();
  await check(records);
  for (const select of await form.locator("select").all())
    await expect(select).toHaveValue("");
  await expect(compare).toBeHidden();

  await school.selectOption(first);
  await compare.selectOption(second);
  const { id } = records.find((r) => r.university === third);
  const target = page.locator(`li[id="${id}"]`);
  await expect(target).toBeHidden();
  await page.evaluate((value) => (location.hash = value), id);
  await expect(target).toBeInViewport();
});
