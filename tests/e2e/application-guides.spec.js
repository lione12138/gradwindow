import { expect, test } from "@playwright/test";

test.use({ javaScriptEnabled: false, viewport: { width: 360, height: 780 } });

async function fits(page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(360);
}

test("a school links to its own requirements and a usable checklist", async ({
  page,
}) => {
  await page.goto("/university/university-of-oxford/");
  await page
    .locator('a[href$="masters-application-checklist/#oxford"]')
    .click();
  await expect(page.locator("#oxford h2")).toBeInViewport();
  await page.locator('.guide-nav a[href="#checklist"]').click();
  const checks = page.getByRole("checkbox");
  await expect(checks).toHaveCount(5);
  await checks.first().check();
  await expect(checks.first()).toBeChecked();
  await expect(checks.last()).not.toBeChecked();
  await fits(page);
});

test("subject advice and coursework examples work without filtering", async ({
  page,
}) => {
  await page.goto("/subjects/data-science/");
  const advice = page.locator(".subject-preparation");
  await advice.locator("summary").click();
  await expect(advice.locator("p").first()).toBeVisible();
  await page
    .locator('a[href$="/guides/data-science-masters-prerequisites/"]')
    .click();
  await page.locator('.guide-nav a[href="#helsinki"]').click();
  await expect(page.locator("#helsinki h2")).toBeInViewport();
  await expect(page.locator(".study-requirements li")).toHaveCount(3);
  await fits(page);
});

test("country timeline keeps the university directory accessible", async ({
  page,
}) => {
  await page.goto("/country/united-kingdom/");
  const first = page.locator(".country-timeline details").first();
  if (await first.count()) {
    const example = first.locator("[data-event]").first();
    await expect(example).toBeVisible();
    const more = first.locator(".timeline-schools");
    if (await more.count()) {
      await more.locator("summary").click();
      await expect(more.locator("li a").first()).toBeVisible();
      await fits(page);
    }
    await first.locator(":scope > summary").click();
    await expect(example).toBeHidden();
    await page.locator('a[href="#university-directory"]').click();
    await expect(page.locator("#university-directory")).toBeInViewport();
  }
  await expect(page.locator(".country-schools li").first()).toBeVisible();
  await fits(page);
});

test.describe("signed-out account link", () => {
  test.use({ javaScriptEnabled: true });

  test("the checklist points to the account view", async ({ page }) => {
    await page.goto("/guides/masters-application-checklist/");
    await page.locator('#checklist a[href$="#my-account"]').click();
    await expect(page.locator("#my-account")).toBeVisible();
  });
});
