import { expect, test } from "@playwright/test";
import { uclWindowRows } from "./ucl-windows.fixture.js";

const school = "ucl-university-college-london";

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-10-26T12:00:00Z"));
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
  await page.route("**/data/frontend-closed.json", (route) =>
    route.fulfill({ json: { records: { rows: [] } } }),
  );
  await page.route("**/data/frontend-start*.json", (route) => route.abort());
  await page.route("**/data/frontend-index.json", async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    const index = payload.universities.findIndex((u) => u.id === school);
    const dict = payload.records.dictionaries;
    const rows = uclWindowRows(index, dict).slice(0, 4);
    for (const row of rows) row[18] = dict.trustStatuses.indexOf("current");
    payload.records.rows = rows.reverse();
    await route.fulfill({ response, json: payload });
  });
});

test("grouping by deadline separates one school's dates and keeps same-day programme actions", async ({
  page,
}) => {
  await page.goto(`/?university=${school}&sort=opens`);
  const parent = page.locator("[data-provenance] .university-group-parent");
  await expect(parent).toHaveCount(1);
  const deadline = page.locator('[data-board-mode="deadline"]');
  await deadline.focus();
  await page.keyboard.press("Enter");
  await expect(deadline).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/group=deadline/);
  await expect(page).toHaveURL(/sort=opens/);
  await expect(page).toHaveURL(/university=ucl-university-college-london/);
  await expect(parent).toHaveCount(0);
  const section = page.locator(
    '[data-status="open"][data-provenance="official"]',
  );
  const dates = section.locator(".deadline-divider time");
  await expect(dates).toHaveCount(2);
  await expect(dates.first()).toHaveAttribute("datetime", "2027-06-25");
  await expect(dates.last()).toHaveAttribute("datetime", "2027-08-27");
  await expect(section.locator(".window-card-row")).toHaveCount(2);
  await section.locator(".window-group-toggle").first().click();
  const child = section.locator(".window-group-child");
  await expect(child).toHaveCount(1);
  await expect(child.locator(".source-link")).toHaveAttribute(
    "href",
    /ucl\.ac\.uk/,
  );
  await expect(child.locator(".calendar-menu")).toHaveCount(1);
  await expect(child.locator(".favorite-button")).toHaveCount(1);
  await page.reload();
  await expect(dates).toHaveCount(2);
  await expect(deadline).toHaveAttribute("aria-pressed", "true");
  await page.locator('[data-board-mode="school"]').click();
  await expect(page).not.toHaveURL(/group=deadline/);
  await expect(page).toHaveURL(/sort=opens/);
  await expect(parent).toHaveCount(1);
});

test("date grouping keeps catalogue-only schools accessible and supports Chinese on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto("/?status=all&group=deadline");
  await expect(page.locator(".deadline-divider").first()).toBeVisible();
  await expect(
    page.getByRole("button", { name: "按截止日期", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(
    page.locator('[data-school-id="university-of-oxford"]'),
  ).toHaveCount(1);
  await page.getByRole("button", { name: "按学校", exact: true }).click();
  await expect(page.locator(".deadline-divider")).toHaveCount(0);
  await expect(page.locator(".window-card-row[data-school-id]")).toHaveCount(
    20,
  );
});
