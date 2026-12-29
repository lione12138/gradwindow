import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

test.beforeEach(async ({ page }) => {
  await page.goto("/subjects/");
  test.skip(
    (await page.locator('meta[name="robots"][content*="noindex"]').count()) > 0,
    "No subjects meet the publication threshold",
  );
  await expect(page.locator(".landing-card h3 a").first()).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("searching subjects narrows the directory locally and reset restores it", async ({
  page,
}) => {
  const form = page.locator("form.subject-search");
  const search = form.locator('input[type="search"]');
  const cards = page.locator(".landing-card:visible h3 a");
  const names = await cards.allTextContents();
  const longest = names.reduce((a, b) => (a.length > b.length ? a : b));
  const requests = [];
  page.on("request", (request) => {
    if (["fetch", "xhr", "document"].includes(request.resourceType()))
      requests.push(request.url());
  });

  if (names.includes("Cybersecurity")) {
    await search.fill("  CYBER  security  ");
    await expect(cards).toHaveText(["Cybersecurity"]);
  }
  if (names.includes("Artificial Intelligence")) {
    await search.fill("AI");
    await expect(cards).toHaveText(["Artificial Intelligence"]);
  }
  await search.fill(longest);
  await expect(cards).toHaveText([longest]);
  await expect(page.locator("section[data-area]:visible")).toHaveCount(1);
  await search.fill("zzznomatchzzz");
  await expect(cards).toHaveCount(0);
  await expect(page.locator("section[data-area]:visible")).toHaveCount(0);
  await expect(form.locator("output[aria-live]")).toContainText(
    "No matching subjects",
  );
  await form.locator('button[type="reset"]').click();
  await expect(search).toHaveValue("");
  await expect(cards).toHaveText(names);
  expect(requests).toEqual([]);
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("area links reach sections with readable subject links", async ({
    page,
  }) => {
    await expect(page.locator("form.subject-search")).toBeHidden();
    const links = page.locator('nav.subject-areas a[href^="#area-"]');
    const ids = await page
      .locator("section[data-area]")
      .evaluateAll((sections) => sections.map((s) => "#" + s.id));
    expect(ids.length).toBeGreaterThan(0);
    expect(
      await links.evaluateAll((anchors) => anchors.map((a) => a.hash)),
    ).toEqual(ids);
    await links.last().click();
    const target = page.locator("section[data-area]:target");
    await expect(target).toBeInViewport();
    await expect(
      target.locator(".landing-card h3 a[href]").first(),
    ).toBeVisible();
  });
});
