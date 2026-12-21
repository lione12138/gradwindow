import { expect, test } from "@playwright/test";

async function openCalendar(page) {
  await page.clock.setFixedTime(new Date("2031-04-05T12:00:00Z"));
  await page.route("**/data/frontend-index.json", (route) =>
    route.fulfill({
      json: {
        universities: [
          { id: "example", school: "Example University", qsRank: 1 },
        ],
        records: {
          dictionaries: {
            scopes: [["example-one", "programme", "Example programme"]],
            intakes: [["Fall 2031"]],
            urls: ["https://example.org/apply"],
          },
          rows: Array.from({ length: 6 }, (_, i) => [
            `event-${i}`,
            0,
            0,
            0,
            -1,
            -1,
            "2031-04-05",
            "2031-04-29",
            0,
            0,
          ]),
        },
      },
    }),
  );
  await page.route("**/data/frontend-closed.json", (route) =>
    route.fulfill({ json: { records: { rows: [] } } }),
  );
  await page.route("**/data/programme-translations.json", (route) =>
    route.fulfill({ json: { translations: {} } }),
  );
  await page.goto("/calendar.html");
  await expect(page.locator(".calendar-list-item")).toHaveCount(12);
}

test("calendar date selection works without horizontal scrolling on phones", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await openCalendar(page);
  const day = page.locator('[data-calendar-day="2031-04-29"]');
  await expect(day.locator(".calendar-count")).toHaveText("6");
  for (const width of [320, 390]) {
    await page.setViewportSize({ width, height: 780 });
    for (const selector of [".calendar-page-panel", ".calendar-grid"]) {
      expect(
        await page
          .locator(selector)
          .evaluate((el) => el.scrollWidth <= el.clientWidth),
      ).toBe(true);
    }
  }
  await day.click();
  await expect(day).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".calendar-list-item.deadline")).toHaveCount(6);
  await expect(page.locator(".calendar-list-item.open")).toHaveCount(0);
  await expect(page.locator("#calendar-agenda-title")).toBeFocused();
  await page.locator("#language-toggle").click();
  await expect(page.locator("#calendar-agenda-title")).toContainText("4月29日");
  await page.locator("#calendar-clear-day").click();
  await expect(day).toBeFocused();
  await expect(page.locator(".calendar-list-item")).toHaveCount(12);
  await day.click();
  await page.locator("#calendar-next").click();
  await expect(page.locator("#calendar-clear-day")).toBeHidden();
  await expect(page.locator("#calendar-month-label")).toContainText("5月");
});

test("desktop links, more events and keyboard date navigation", async ({
  page,
}) => {
  await openCalendar(page);
  const day = page.locator('[data-calendar-day="2031-04-05"]');
  await expect(day).toHaveAttribute("aria-current", "date");
  const cell = page.locator(".calendar-cell.today");
  await expect(cell.locator("a.calendar-event")).toHaveCount(4);
  await expect(cell.locator("a.calendar-event").first()).toHaveAttribute(
    "href",
    "https://example.org/apply",
  );
  await cell.locator(".calendar-more").press("Enter");
  await expect(page.locator(".calendar-list-item")).toHaveCount(6);
  await page.keyboard.press("Escape");
  await expect(day).toBeFocused();
  await day.press("ArrowRight");
  const empty = page.locator('[data-calendar-day="2031-04-06"]');
  await expect(empty).toBeFocused();
  await empty.press("Space");
  await expect(page.locator("#calendar-list")).toContainText(
    "No events on this day",
  );
  await empty.click();
  await expect(page.locator(".calendar-list-item")).toHaveCount(12);
  await day.click();
  await page.locator("#calendar-qs").selectOption("50");
  await expect(page.locator("#calendar-clear-day")).toBeHidden();
});
