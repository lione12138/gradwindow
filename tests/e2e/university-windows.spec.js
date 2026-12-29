import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

const school = "/university/university-of-pennsylvania/";
const round = '.window-rounds > li[id^="window-"]';

test.beforeEach(async ({ page }) => {
  await page.goto(school);
  await expect(page.locator(round).first()).toBeVisible();
});

test("programme and status filters keep only matching individual rounds", async ({
  page,
}) => {
  const form = page.locator(".window-finder");
  const search = form.locator("#find-window");
  const status = form.locator("#filter-window-status");
  const output = form.locator("output");
  const visible = page.locator(round + ":visible");
  const rows = await page.locator(round).evaluateAll((nodes) =>
    nodes.map((row) => ({
      id: row.id,
      status: row.dataset.status,
      title: row.parentElement.closest("li").querySelector("strong")
        .textContent,
    })),
  );
  async function check(expected) {
    await expect(visible).toHaveCount(expected.length);
    expect(
      await visible.evaluateAll((nodes) => nodes.map((n) => n.id)),
    ).toEqual(expected.map((r) => r.id));
    if (expected.length)
      await expect(output).toHaveText(
        `Showing ${expected.length} of ${rows.length} windows`,
      );
    else await expect(output).toContainText("No matching windows");
  }

  await check(rows);
  for (const value of ["open", "future", "closed"]) {
    await status.selectOption(value);
    await check(rows.filter((r) => r.status === value));
  }

  const chosen = rows.reduce((a, b) =>
    a.title.length > b.title.length ? a : b,
  );
  await status.selectOption(chosen.status);
  const title = chosen.title.toLowerCase();
  await search.fill("  " + title + "  ");
  await check(
    rows.filter(
      (r) =>
        r.status === chosen.status &&
        title.split(/\s+/).every((w) => r.title.toLowerCase().includes(w)),
    ),
  );
  await search.fill("zzznomatchzzz");
  await check([]);
  await expect(page.locator("section[data-windows]:visible")).toHaveCount(0);
  await form.locator('button[type="reset"]').click();
  await expect(search).toHaveValue("");
  await expect(status).toHaveValue("");
  await check(rows);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("a round fragment reveals a hidden target even on repeat visits", async ({
  page,
}) => {
  const link = page.locator('.window-highlight a[href^="#window-"]').first();
  const hash = (await link.count())
    ? await link.getAttribute("href")
    : "#" + (await page.locator(round).first().getAttribute("id"));
  const target = page.locator(hash);
  const search = page.locator("#find-window");
  await search.fill("zzznomatchzzz");
  await expect(target).toBeHidden();
  await page.evaluate((value) => (location.hash = value), hash);
  await expect(target).toBeInViewport();
  await expect(search).toHaveValue("");

  if (await link.count()) {
    await search.fill("zzznomatchzzz");
    await expect(target).toBeHidden();
    await link.click();
    await expect(target).toBeInViewport();
  }
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("all original rounds and their deadline links remain readable", async ({
    page,
  }) => {
    const form = page.locator(".window-finder");
    await expect(form).toHaveCount(1);
    await expect(form).toBeHidden();
    const rows = page.locator(round);
    await expect(rows.locator('a[href*="/deadline/"]:visible')).toHaveCount(
      await rows.count(),
    );
    const id = await rows.last().getAttribute("id");
    await page.goto(school + "#" + id);
    await expect(page.locator("li:target")).toBeInViewport();
  });
});
