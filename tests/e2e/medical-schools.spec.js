import { expect, test } from "@playwright/test";

test("medical board links to reviewed deadlines and keeps undated routes separate", async ({
  page,
}) => {
  await page.goto("/business-schools.html");
  await page.locator('.degree-nav a[href="./medical-schools.html"]').click();
  await expect(page.locator(".degree-nav [aria-current=page]")).toHaveText(
    "Medicine",
  );
  const search = page.locator("#medical-search");
  await search.fill("香港中文");
  const programme = page.locator(".medical-programme-row");
  await expect(programme).toHaveCount(1);
  await expect(programme).toContainText("Non-JUPAS");
  await expect(programme.locator(".medical-timing")).toContainText(
    "7 Jan 2027",
  );
  await expect(programme.locator(".medical-timing a").last()).toHaveAttribute(
    "href",
    /^https:\/\/admission\.cuhk\.edu\.hk\//,
  );
  await programme.locator(".calendar-menu-trigger").click();
  const downloading = page.waitForEvent("download");
  await programme.locator(".calendar-menu button").last().click();
  expect((await downloading).suggestedFilename()).toContain(
    "mbchb-2027-regular-round-deadline.ics",
  );
  await search.fill("stanford");
  await page.locator('[data-route="graduate"]').click();
  await expect(programme).toContainText("Check school website");
  await expect(programme.locator(".calendar-menu")).toHaveCount(0);
  await expect(programme.locator(".medical-evidence")).toHaveAttribute(
    "href",
    /med\.stanford\.edu/,
  );
  await page.locator("#medical-status").selectOption("confirmed");
  await expect(page.locator("#medical-empty")).toBeVisible();
  await page.locator("#medical-status").selectOption("undated");
  await page.locator("[data-board-mode=deadline]").click();
  await page.reload();
  await expect(page.locator("[data-board-mode=deadline]")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(programme).toHaveCount(1);
  await page.locator("#language-toggle").click();
  await expect(programme).toContainText("斯坦福大学医学院");
  await expect(programme).toContainText("需大学学习经历");
});

test("multiple medical rounds count as one programme and remain usable on phones", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/medical-schools.html?q=复旦");
  await expect(page.locator("#medical-count")).toContainText("2 programmes");
  const nav = page.locator(".degree-nav a");
  expect(
    await nav.evaluateAll(
      (links) => new Set(links.map((a) => a.offsetTop)).size,
    ),
  ).toBe(1);
  await page.locator("#language-toggle").click();
  await page.locator("#mobile-status").selectOption("direct");
  await page.locator("#mobile-filter-toggle").click();
  await page.locator("#medical-country").selectOption("China (Mainland)");
  await page.locator("#medical-status").selectOption("confirmed");
  await page.locator("#mobile-filter-apply").click();
  await page.locator("[data-board-mode=deadline]").click();
  const rows = page.locator(".medical-programme-row");
  expect(await rows.count()).toBeGreaterThan(2);
  await expect(rows.first().locator(".medical-evidence")).toBeVisible();
  await expect(rows.first().locator(".calendar-menu-trigger")).toBeVisible();
  await expect(page.locator(".university-group-parent")).toHaveCount(0);
  for (const width of [320, 390, 768, 1280]) {
    await page.setViewportSize({ width, height: 844 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
});
