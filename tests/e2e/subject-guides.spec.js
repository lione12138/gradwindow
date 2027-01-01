import { expect, test } from "@playwright/test";

test.use({ javaScriptEnabled: false, viewport: { width: 320, height: 760 } });

async function fits(page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize().width);
}

test("the architecture guide separates Berkeley degrees and links to the portfolio example", async ({
  page,
}) => {
  await page.goto("/guides/");
  await page.locator('.subject-areas a[href="#area-engineering"]').click();
  const item = page.locator("#area-engineering li").filter({
    has: page.getByRole("link", { name: "Architecture", exact: true }),
  });
  await expect(item.locator("small")).toHaveText(
    "UC Berkeley · UBC Vancouver · Lund",
  );
  await item.getByRole("link").click();
  const jump = page.locator(".guide-options");
  for (const id of ["berkeley-march", "berkeley-ms"]) {
    await jump.locator('a[href="#' + id + '"]').click();
    await expect(page.locator("#" + id + " h2")).toBeInViewport();
  }
  await page.locator('a[href="#example"]').click();
  await expect(page.locator("#example h2")).toBeInViewport();
  await expect(page.locator("#example")).toContainText("below 10 MB");
  await fits(page);
});

test("the health section leads to the online MPH experience rule", async ({
  page,
}) => {
  await page.goto("/guides/");
  await page.locator('.subject-areas a[href="#area-health"]').click();
  await expect(page.locator("#area-health h2")).toBeInViewport();
  await page
    .locator("#area-health")
    .getByRole("link", { name: "Public health", exact: true })
    .click();
  await page.locator('.guide-options a[href="#brown"]').click();
  const brown = page.locator("#brown");
  await expect(brown.locator("h2")).toBeInViewport();
  await expect(brown).toContainText("one year of work experience");
  await expect(brown.locator('.guide-sources a[href^="https://"]')).toHaveCount(
    2,
  );
  await fits(page);
});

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
