import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
  await page.clock.setFixedTime(new Date("2026-12-28T12:00:00Z"));
});

test("Oxford separates the scholarship date from the noon March closing time", async ({
  page,
}) => {
  const url =
    "/?university=university-of-oxford&status=deadlines&group=deadline&q=Engineering+Biology";
  await page.goto(url);
  const row = page.locator(
    '[data-deadline-only][data-programme-id="oxford-artificial-intelligence-for-engineering-biology-msc-full-time"]',
  );
  await expect(row).toHaveAttribute("data-closes-at", "2027-03-02");
  await expect(row.locator("td").nth(5)).toContainText("12:00 (UTC+0)");
  await expect(row).toContainText("27 January 2027");
  await expect(row.locator(".program-link")).toHaveAttribute(
    "href",
    /^https:\/\/evision\.ox\.ac\.uk\//,
  );
  await expect(row.locator(".calendar-menu")).toHaveCount(0);
  await page.clock.setFixedTime(new Date("2027-03-02T12:00:00Z"));
  await page.reload();
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    "0",
  );
  await expect(row).toHaveCount(0);
});

test("Melbourne keeps the two domestic March intakes separate", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=the-university-of-melbourne&status=deadlines&group=deadline&q=Banking+and+Finance+Law",
  );
  const rows = page.locator(
    '[data-deadline-only][data-programme-id="melbourne-master-of-banking-and-finance-law-526aa"]',
  );
  await expect(rows).toHaveCount(5);
  await expect(rows.first()).toContainText("本地/国内申请人");
  await expect(rows.first()).toContainText("首门课");
  await expect(rows.first()).toHaveAttribute("data-closes-at", "2027-02-12");
  await expect(rows.first()).toContainText("年初入学截止日");
  await expect(rows.nth(1)).toHaveAttribute("data-closes-at", "2027-02-13");
  await expect(rows.nth(1)).toContainText("秋季（3 月）");
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
});
