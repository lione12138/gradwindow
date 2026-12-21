import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
  await page.addInitScript(() => {
    localStorage.setItem("gradwindow:language", "zh");
    Object.defineProperty(window, "GRADWINDOW_CONFIG", {
      get: () => ({ roadmapUrl: "https://sample.test" }),
      set: () => {},
    });
  });
  await page.route("https://sample.test/**", (route) =>
    route.fulfill({
      json: { proposals: [] },
      headers: { "Access-Control-Allow-Origin": "*" },
    }),
  );
});

test("the two degree boards share navigation and keep the active study level", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/undergraduate.html");
  const current = page.locator(".degree-nav [aria-current=page]");
  await expect(current).toHaveText("本科");
  await page.locator('.degree-nav a[href="./business-schools.html"]').click();
  await expect(current).toHaveText("商学院");
  await page.locator(".nav-more-menu summary").click();
  await page.locator('.nav-more-menu a[href="./contact.html"]').click();
  await expect(page.locator("#contact-panel")).toBeVisible();
  await page.locator("#theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.locator("#language-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("tablets keep direct tracker, calendar and saved links above the mobile breakpoint", async ({
  page,
}) => {
  await page.setViewportSize({ width: 820, height: 1024 });
  for (const path of [
    "/",
    "/undergraduate.html",
    "/business-schools.html",
    "/calendar.html",
    "/contact.html",
    "/roadmap.html",
  ]) {
    await page.goto(path);
    const links = page.locator(".header-nav > a");
    await expect(links).toHaveCount(3);
    for (const link of await links.all()) await expect(link).toBeVisible();
    await expect(page.locator(".header-nav > .calendar-nav")).toHaveAttribute(
      "href",
      "./calendar.html",
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(820);
  }
});

test("source directory opens a school page with the shared stylesheet", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/sources.html");
  const sheet = page.locator('link[rel="stylesheet"]');
  const version = new URL(await sheet.evaluate((link) => link.href)).search;
  expect(version).toMatch(/^\?v=[0-9a-f]+$/);
  const list = page.locator(".browse-grid details").first();
  await list.locator("summary").click();
  await expect(list.locator("a").first()).toBeVisible();
  await page.locator(".source-directory tbody a").first().click();
  await expect(page).toHaveURL(/\/university\//);
  await expect(page.locator("main h1")).toHaveCSS("font-size", "24px");
  expect(new URL(await sheet.evaluate((link) => link.href)).search).toBe(
    version,
  );
});

test("empty saved view explains how to save and the alert form collapses", async ({
  page,
}) => {
  await page.goto("/?saved=1");
  await expect(page.locator("#empty-state strong")).toHaveText("还没有收藏");
  const toggle = page.locator(".subscribe-disclosure summary");
  await toggle.click();
  await expect(page.locator("#subscribe-email")).toBeVisible();
  await toggle.click();
  await expect(page.locator("#subscribe-email")).toBeHidden();
});

test("tablet filters keep the export action within reach", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 960 });
  await page.goto("/");
  await page.locator("#mobile-filter-toggle").click();
  const panel = page.locator("#advanced-filter-panel");
  await expect(panel).toBeVisible();
  const end = await panel
    .locator("#export-favorites")
    .evaluate((el) => el.getBoundingClientRect().right);
  expect(end).toBeLessThanOrEqual(820);
});

test("password advice only appears when choosing a new password", async ({
  page,
}) => {
  await page.goto("/");
  await page.locator("#auth-toggle").click();
  const advice = page.locator('[data-i18n="passwordHelp"]');
  await expect(advice).toBeHidden();
  await page.locator('[data-auth-mode="register"]').click();
  await expect(advice).toBeVisible();
  await page.locator('[data-auth-mode="code"]').click();
  await expect(page.locator("#auth-password")).toBeHidden();
  await expect(advice).toBeHidden();
});

test("mobile vote statistics retain their column labels", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("https://sample.test/admin/roadmap/stats", (route) =>
    route.fulfill({
      json: {
        proposals: [{ title: { zh: "测试项目" }, source: "owner", votes: 1 }],
      },
      headers: {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "authorization",
      },
    }),
  );
  await page.goto("/admin.html");
  await page.locator("#admin-api-key").fill("mock-key");
  await page.locator("#admin-auth-form button").click();
  const labels = await page.locator(".admin-table th").allTextContents();
  await expect(page.locator("#admin-proposals td")).toHaveCount(labels.length);
  const cells = page.locator("#admin-proposals td");
  expect(
    await cells.evaluateAll((list) => list.map((e) => e.dataset.label)),
  ).toEqual(labels);
});
