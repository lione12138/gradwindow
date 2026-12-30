import { expect, test } from "@playwright/test";
import { uclWindowRows } from "./ucl-windows.fixture.js";

test("later board groups stay visible for keyboard focus and print", async ({
  page,
}) => {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.setFixedTime(new Date(day + "T12:00:00"));
  await page.goto("/");
  const groups = page.locator(".application-group[data-provenance]");
  const later = groups.nth(1);
  await expect(groups.first()).toHaveCSS("content-visibility", "visible");
  await expect(later).toHaveCSS("content-visibility", "auto");
  await later.locator("a:visible, button:enabled:visible").first().focus();
  await expect(later).toHaveCSS("content-visibility", "visible");
  await page.locator("#hero-search-input").focus();
  await expect(later).toHaveCSS("content-visibility", "auto");
  await page.emulateMedia({ media: "print" });
  await expect(later).toHaveCSS("content-visibility", "visible");
});

test("reopening a loaded school preserves other schools and keyboard focus", async ({
  page,
}) => {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.setFixedTime(new Date(day + "T12:00:00"));
  await page.goto("/");
  const schools = page.locator(".university-group-parent");
  const first = schools.first();
  const toggle = first.locator(".university-group-toggle");
  const other = schools.nth(1);
  const collapse = page.locator("#collapse-visible-groups");
  const children = page.locator(".university-group-child");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(collapse).toBeDisabled();
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toBeFocused();
  await expect(collapse).toBeEnabled();
  const id = await first.getAttribute("data-university-id");
  const contents = await children.allTextContents();
  expect(contents.length).toBeGreaterThan(0);
  const sibling = await other.elementHandle();
  await page.keyboard.press("Space");
  await expect(children).toHaveCount(0);
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(toggle).toBeFocused();
  await expect(collapse).toBeDisabled();
  await page.keyboard.press("Enter");
  await expect(first).toHaveAttribute("data-university-id", id);
  await expect(children.first()).toHaveAttribute("data-university-group", id);
  await expect(children.first()).toHaveClass(/university-group-child--first/);
  await expect(children.last()).toHaveClass(/university-group-child--last/);
  expect(await children.allTextContents()).toEqual(contents);
  expect(await sibling.evaluate((row) => row.isConnected)).toBe(true);
});

test("the full open board keeps same-day programmes grouped and rechecks an expired day", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-10-26T12:00:00Z"));
  await page.route("**/data/frontend-start.json", (route) => route.abort());
  await page.route("**/data/frontend-index.json", async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    const index = payload.universities.findIndex(
      (u) => u.id === "ucl-university-college-london",
    );
    const dictionaries = payload.records.dictionaries;
    const rows = uclWindowRows(index, dictionaries).slice(0, 4);
    for (const row of rows)
      row[18] = dictionaries.trustStatuses.indexOf("current");
    payload.records.rows = rows;
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/?status=open");
  const toggle = page.locator(".university-group-toggle");
  const expandAll = page.locator("#expand-visible-groups");
  const children = page.locator(".university-group-child");
  const table = await page
    .locator(".university-group-parent")
    .locator("xpath=..")
    .elementHandle();
  await toggle.click();
  await expect(expandAll).toBeDisabled();
  await expect(children).toHaveCount(2);
  expect(await table.evaluate((node) => node.isConnected)).toBe(true);
  await children.first().locator(".window-group-toggle").click();
  await expect(children).toHaveCount(3);
  await toggle.click();
  await expect(children).toHaveCount(0);
  await expect(expandAll).toBeEnabled();
  await toggle.click();
  await expect(children).toHaveCount(3);
  await expect(page.locator(".window-group-child .calendar-menu")).toHaveCount(
    1,
  );
  await expect(
    page.locator(".window-group-child .source-link"),
  ).toHaveAttribute("href", /ucl\.ac\.uk/);
  await page.clock.setFixedTime(new Date("2027-09-01T12:00:00Z"));
  await toggle.click();
  await expect(toggle).toHaveCount(0);
  await expect(page.locator("#count-open")).toHaveText("0");
});
