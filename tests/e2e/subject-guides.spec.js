import { expect, test } from "@playwright/test";

test.use({ javaScriptEnabled: false, viewport: { width: 320, height: 760 } });

async function fits(page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize().width);
}

test("the guide directory keeps both LSE economics routes distinct", async ({
  page,
}) => {
  await page.goto("/guides/");
  await fits(page);
  await page
    .locator(".guide-list")
    .getByRole("link", { name: "Economics", exact: true })
    .click();
  await page.locator('.guide-options a[href="#lse-two-year"]').click();
  await expect(page.locator("#lse-two-year h2")).toBeInViewport();
  await fits(page);
  await page
    .locator("#lse-two-year")
    .getByRole("link", { name: "School deadlines" })
    .click();
  const links = page.locator(
    '.school-guides a[href*="/economics-masters-one-or-two-years/"]',
  );
  await expect(links).toHaveCount(2);
  await links.filter({ hasText: "two-year" }).click();
  await expect(page.locator("#lse-two-year h2")).toBeInViewport();
  await page.locator('.guide-options a[href="#lse"]').click();
  await expect(page.locator("#lse h2")).toBeInViewport();
});

test("subject advice leads to the on-campus analytics requirements", async ({
  page,
}) => {
  await page.goto("/subjects/business-analytics/");
  await page
    .locator(
      'a[href$="/guides/business-analytics-masters-quantitative-background/"]',
    )
    .click();
  await fits(page);
  await page.locator('.guide-options a[href="#ut-austin"]').click();
  await expect(page.locator("#ut-austin h2")).toBeInViewport();
  await expect(
    page.locator(
      '#ut-austin .guide-sources a[href^="https://www.mccombs.utexas.edu/"]',
    ),
  ).toHaveCount(2);
  await page.locator('main a[href$="/subjects/business-analytics/"]').click();
  await expect(page).toHaveURL(/\/subjects\/business-analytics\/$/);
});
