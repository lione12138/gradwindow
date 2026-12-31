import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

const school = "/university/university-of-pennsylvania/";
const round = '.window-rounds > li[id^="window-"]';

test.beforeEach(async ({ page }) => {
  await page.goto(school);
  await expect(page.locator(round).first()).toBeVisible();
});

test("programme, source and status filters keep only matching rounds", async ({
  page,
}) => {
  const form = page.locator(".window-finder");
  const search = form.locator("#find-window");
  const status = form.locator("#filter-window-status");
  const source = form.locator("#filter-window-source");
  const output = form.locator("output");
  const visible = page.locator(round + ":visible");
  const rows = await page.locator(round).evaluateAll((nodes) =>
    nodes.map((row) => ({
      id: row.id,
      status: row.dataset.status,
      source: row.closest("[data-windows]").dataset.windows,
      title: row.parentElement.closest("li").querySelector("strong")
        .textContent,
    })),
  );
  async function check(expected) {
    await expect(visible).toHaveCount(expected.length);
    expect(
      await visible.evaluateAll((nodes) => nodes.map((n) => n.id)),
    ).toEqual(expected.map((r) => r.id));
    if (expected.length) {
      await expect(output).toContainText(
        `Showing ${expected.length} of ${rows.length} rounds`,
      );
      for (const [key, label] of Object.entries({
        official: "verified",
        recurring: "recurring",
        predicted: "estimated",
        "deadline-only": "deadline only",
      })) {
        const count = expected.filter((r) => r.source === key).length;
        if (count) await expect(output).toContainText(`${count} ${label}`);
        else await expect(output).not.toContainText(label);
      }
    } else await expect(output).toContainText("No matching rounds");
  }

  await check(rows);
  for (const value of ["open", "future", "closed"]) {
    await status.selectOption(value);
    await check(rows.filter((r) => r.status === value));
  }

  await status.selectOption("");
  for (const value of new Set(rows.map((r) => r.source))) {
    await source.selectOption(value);
    await check(rows.filter((r) => r.source === value));
  }
  const chosen = rows.reduce((a, b) =>
    a.title.length > b.title.length ? a : b,
  );
  await source.selectOption(chosen.source);
  await status.selectOption(chosen.status);
  const title = chosen.title.toLowerCase();
  await search.fill("  " + title + "  ");
  await check(
    rows.filter(
      (r) =>
        r.source === chosen.source &&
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
  await expect(source).toHaveValue("");
  await check(rows);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("a deadline alone never matches an open or estimated round", async ({
  page,
}) => {
  // This distinction must hold even when the last dated fixture expires.
  await page.route("**/finder-example/", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<form class="window-finder" hidden><input>
        <select id="filter-window-status"><option value="">All</option>
          <option value="unknown">Unknown</option><option value="open">Open</option></select>
        <select id="filter-window-source"><option value="">All</option>
          <option value="predicted">Estimated</option><option value="deadline-only">Deadline only</option></select>
        <output></output></form>
        <section data-windows="predicted"><strong>Finance</strong>
          <ul class="window-rounds"><li id="window-estimate" data-status="open">Estimate</li></ul></section>
        <section data-windows="deadline-only"><strong>Finance</strong>
          <ul class="window-rounds"><li id="window-date" data-status="unknown">Deadline</li></ul></section>
        <script type="module" src="/university-windows.js"></script>`,
    }),
  );
  await page.goto("/finder-example/");
  const output = page.locator("output");
  const status = page.locator("#filter-window-status");
  const source = page.locator("#filter-window-source");
  await status.selectOption("open");
  await expect(output).toHaveText("Showing 1 of 2 rounds · 1 estimated");
  await source.selectOption("deadline-only");
  await expect(output).toContainText("no confirmed opening date");
  await expect(page.locator(round + ":visible")).toHaveCount(0);
  await status.selectOption("unknown");
  await expect(output).toHaveText("Showing 1 of 2 rounds · 1 deadline only");
  await expect(page.locator("#window-date")).toBeVisible();
  await source.selectOption("predicted");
  await expect(page.locator(round + ":visible")).toHaveCount(0);
  await page.evaluate(() => (location.hash = "#window-date"));
  await expect(page.locator("#window-date")).toBeVisible();
  await expect(source).toHaveValue("");
  await expect(status).toHaveValue("");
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
    const dated = page.locator(`${round}:not([data-status="unknown"])`);
    await expect(dated.locator('a[href*="/deadline/"]:visible')).toHaveCount(
      await dated.count(),
    );
    await expect(
      page.locator('[data-windows="deadline-only"] a[href*="/deadline/"]'),
    ).toHaveCount(0);
    const id = await rows.last().getAttribute("id");
    await page.goto(school + "#" + id);
    await expect(page.locator("li:target")).toBeInViewport();
  });
});
