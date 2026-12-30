import { expect, test } from "@playwright/test";

function requests(page) {
  const paths = [];
  page.on("request", (r) => {
    const path = new URL(r.url()).pathname;
    if (path.startsWith("/data/")) paths.push(path.slice(6));
  });
  return paths;
}

const results = "#results-school-count[data-count]";
const input = "#hero-search-input";
const searchPattern = "**/data/search/*.json";

function expectSearchFiles(files, count) {
  expect(files.filter((file) => file.startsWith("search/"))).toHaveLength(
    count,
  );
  expect(files.some((file) => file.startsWith("search-windows/"))).toBe(false);
  expect(files).not.toContain("search-controls.json");
}

async function useLegacyStartup(page) {
  await page.route("**/data/frontend-start*.json", async (route) => {
    const payload = await (await route.fetch()).json();
    delete payload.searchControls;
    await route.fulfill({ json: payload });
  });
}

test.beforeEach(async ({ page }) => {
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
});

for (const width of [390, 1440]) {
  test(`later search groups support keyboard and calendar actions at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/?q=Computer+Science");
    await expect(page.locator(results)).toBeVisible();
    const count = await page.locator(results).getAttribute("data-count");
    const group = page
      .locator(".search-window-group:not(:first-child)")
      .filter({
        has: page.locator(".calendar-menu-trigger"),
      })
      .last();
    await expect(group).toHaveCSS("content-visibility", "auto");
    const trigger = group.locator(".calendar-menu-trigger").first();
    await trigger.focus();
    await expect(trigger).toBeFocused();
    await trigger.press("Enter");
    const actions = group.locator(
      ".calendar-menu[open] .calendar-menu-options",
    );
    await expect(actions).toBeVisible();
    await expect(group).toHaveCSS("content-visibility", "visible");
    if (width === 390) await expect(actions).toBeInViewport({ ratio: 1 });
    await trigger.press("Tab");
    await expect(actions.locator("a").first()).toBeFocused();
    await expect(page.locator(results)).toHaveAttribute("data-count", count);
    await page.emulateMedia({ media: "print" });
    await expect(page.locator(".search-window-group").nth(1)).toHaveCSS(
      "content-visibility",
      "visible",
    );
  });
}

test("fast typing avoids an intermediate full catalogue and reuses candidate files", async ({
  page,
}) => {
  const files = requests(page);
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  await page
    .locator(input)
    .pressSequentially("Computer Science", { delay: 25 });
  await expect(page).toHaveURL(/q=Computer\+Science/);
  await expect(
    page.locator(".active-filter-chip").filter({ hasText: "Computer Science" }),
  ).toBeVisible();
  expectSearchFiles(files, 1);
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("reviewed-deadlines.json");
  await page.locator(input).fill("M");
  await page.locator(input).fill("");
  await expect(page).not.toHaveURL(/q=/);
  expect(files).not.toContain("programme-search.json");
});

function snapshot(page) {
  return page.evaluate(() => {
    const all = (selector) => [...document.querySelectorAll(selector)];
    return {
      schools: document.querySelector("#results-school-count").dataset.count,
      counts: all('.status-tab [id^="count-"]').map((node) => node.textContent),
      options: all("#applicant-filter option, #intake-filter option").map(
        (option) => option.value,
      ),
      rows: all("#application-groups .window-card-row").map((row) => [
        row.dataset.groupKey,
        row.querySelector("[data-favorite-key]")?.dataset.favoriteKey,
        row.querySelector(".program-link")?.href,
      ]),
    };
  });
}

async function fullSearch(page, query) {
  await page.goto("/?q=" + encodeURIComponent(query) + "&status=open");
  await expect(page.locator(results)).toBeVisible();
  return snapshot(page);
}

async function pauseSearchClock(page) {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.install({ time: new Date(day + "T11:59:00") });
  await page.clock.pauseAt(new Date(day + "T12:00:00"));
}

async function stallFirstHomeSearch(page, expectedQuery) {
  await pauseSearchClock(page);
  const expected = await fullSearch(page, expectedQuery);
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route(
    searchPattern,
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  const pending = page.waitForRequest(searchPattern);
  const search = page.locator(input);
  await search.fill("MIT");
  return { expected, files, search, original: await pending, release };
}

function expectNoFullBoard(files) {
  for (const file of [
    "frontend-start.json",
    "frontend-index.json",
    "frontend-closed.json",
    "programme-search.json",
    "reviewed-deadlines.json",
  ])
    expect(files).not.toContain(file);
}

test("a stalled home search retries its partition once and reuses the result", async ({
  page,
}) => {
  const { expected, files, search, original, release } =
    await stallFirstHomeSearch(page, "MIT");
  try {
    await page.clock.fastForward(3999);
    expectSearchFiles(files, 1);
    const retry = page.waitForRequest(original.url() + "?retry=1");
    await page.clock.fastForward(1);
    await retry;
    await expect.poll(() => snapshot(page)).toEqual(expected);
    expectSearchFiles(files, 2);
  } finally {
    release();
    await page.clock.resume();
  }
  await search.fill("UCL");
  await expect(
    page.locator(".active-filter-chip").filter({ hasText: "UCL" }),
  ).toBeVisible();
  expectSearchFiles(files, 3);
  await search.fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expectSearchFiles(files, 3);
  expectNoFullBoard(files);
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("an abandoned stalled partition never retries or replaces a newer query", async ({
  page,
}) => {
  const { expected, files, search, original, release } =
    await stallFirstHomeSearch(page, "UCL");
  try {
    await page.clock.fastForward(1000);
    const next = page.waitForRequest(searchPattern);
    await search.fill("UCL");
    expect((await next).url()).not.toBe(original.url());
    await expect.poll(() => snapshot(page)).toEqual(expected);
    await page.clock.fastForward(3000);
  } finally {
    release();
    await page.clock.resume();
  }
  // Wait for the intercepted request to settle, even if it was aborted.
  await (await original.response())?.finished();
  await expect(page).toHaveURL(/q=UCL$/);
  await expect(search).toHaveValue("UCL");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expectSearchFiles(files, 2);
  expectNoFullBoard(files);
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("home searches match the full board and clearing reuses the home data", async ({
  page,
}) => {
  const mit = await fullSearch(page, "MIT");
  const cs = await fullSearch(page, "计算机科学");
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const home = await snapshot(page);
  const files = requests(page);
  const search = page.locator(input);
  await search.focus();
  expectSearchFiles(files, 0);
  await search.fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(mit);
  await search.fill("计算机科学");
  await expect.poll(() => snapshot(page)).toEqual(cs);
  await search.fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(mit);
  expect(files).not.toContain("programme-translations.json");
  await search.clear();
  await expect(page).not.toHaveURL(/q=/);
  await expect.poll(async () => (await snapshot(page)).rows).toEqual(home.rows);
  await expect(page.locator(results)).toHaveAttribute(
    "data-count",
    home.schools,
  );
  expectSearchFiles(files, 2);
  for (const file of [
    "frontend-start.json",
    "frontend-index.json",
    "frontend-closed.json",
    "programme-search.json",
    "reviewed-deadlines.json",
    "search-deadlines.json",
  ])
    expect(files).not.toContain(file);
});

test("returning to the first of five searches reuses its entire result", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  const search = page.locator(input);
  for (const q of ["MIT", "NUS", "NYU", "HKU", "UCL"]) {
    await search.fill(q);
    await expect(
      page.locator(".active-filter-chip").filter({ hasText: q }),
    ).toBeVisible();
    if (q === "MIT") await expect.poll(() => snapshot(page)).toEqual(expected);
  }
  expectSearchFiles(files, 5);
  expect(new Set(files.filter((f) => f.startsWith("search/"))).size).toBe(5);
  await page.route(searchPattern, (route) => route.abort());
  await search.fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expectSearchFiles(files, 5);
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("reviewed-deadlines.json");
});

test("a missing window section on the home board recovers all matching history", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  await page.route(searchPattern, async (route) => {
    const payload = await (await route.fetch()).json();
    delete payload.windows;
    await route.fulfill({ json: payload });
  });
  await page.locator(input).fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expect(files).toContain("frontend-closed.json");
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("backspacing to a pending query still renders its complete results", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route(searchPattern, async (route) => {
    await gate;
    await route.continue();
  });
  const pending = page.waitForRequest(searchPattern);
  const search = page.locator(input);
  await search.fill("MIT");
  await pending;
  const form = page.locator("#hero-search-form");
  await expect(form).toHaveAttribute("aria-busy", "true");
  await search.press("x");
  await search.press("Backspace");
  release();
  await expect.poll(() => snapshot(page)).toEqual(expected);
  await expect(form).not.toHaveAttribute("aria-busy", "true");
  await expect(page).toHaveURL(/q=MIT$/);
});

test("older startup data gets matching controls without the entire archive", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await useLegacyStartup(page);
  const files = requests(page);
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  await page.locator(input).fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expect(files.filter((f) => f === "search-controls.json")).toHaveLength(1);
  expect(files).not.toContain("frontend-closed.json");
});

test("a stale directory cannot associate dates with different schools", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await useLegacyStartup(page);
  await page.route("**/data/search-controls.json", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.universityIds.reverse();
    await route.fulfill({ json: data });
  });
  const files = requests(page);
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  await page.locator(input).fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expect(files).toContain("search-controls.json");
  expect(files).toContain("frontend-closed.json");
});

test("a small school hint can be reused but never submits a partial word", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  const search = page.locator(input);
  const hint = page.waitForRequest(searchPattern);
  await search.pressSequentially("MI");
  await hint;
  await expect(page).not.toHaveURL(/q=MIT/);
  await search.press("T");
  await expect(page).toHaveURL(/q=MIT$/);
  expectSearchFiles(files, 1);
  expect(files).not.toContain("frontend-closed.json");
});

test("idle decoding drops a damaged school hint without fetching the full catalogue", async ({
  page,
}) => {
  await pauseSearchClock(page);
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const home = await snapshot(page);
  await page.evaluate(() => {
    window.idleHints = [];
    window.requestIdleCallback = (job) => window.idleHints.push(job);
  });
  await page.route(
    searchPattern,
    async (route) => {
      const file = await (await route.fetch()).json();
      file.windows.part = "search/outdated";
      await route.fulfill({ json: file });
    },
    { times: 1 },
  );
  const files = requests(page);
  const search = page.locator(input);
  await search.pressSequentially("MI");
  await expect
    .poll(() => page.evaluate(() => window.idleHints.length))
    .toBeGreaterThan(0);
  await page.evaluate(() => {
    for (const job of window.idleHints.splice(0))
      job({ timeRemaining: () => 10 });
  });
  expect(await snapshot(page)).toEqual(home);
  await expect(page).not.toHaveURL(/q=/);
  expectSearchFiles(files, 1);
  await search.press("T");
  await page.clock.resume();
  await expect(page).toHaveURL(/q=MIT$/);
  await expect(
    page.locator(".active-filter-chip").filter({ hasText: "MIT" }),
  ).toBeVisible();
  expectSearchFiles(files, 2);
  expectNoFullBoard(files);
});

for (const connection of [{ saveData: true }, { effectiveType: "2g" }]) {
  test(`a constrained connection skips hints but allows real searches (${connection.effectiveType || "save data"})`, async ({
    page,
  }) => {
    await pauseSearchClock(page);
    await page.addInitScript((value) => {
      Object.defineProperty(navigator, "connection", { value });
    }, connection);
    await page.goto("/");
    await expect(page.locator(results)).toBeVisible();
    const files = requests(page);
    const search = page.locator(input);
    await search.pressSequentially("MI");
    await expect(search).toHaveValue("MI");
    expectSearchFiles(files, 0);
    await search.press("T");
    await page.clock.resume();
    await expect(page).toHaveURL(/q=MIT$/);
    expectSearchFiles(files, 1);
    expectNoFullBoard(files);
  });
}

test("short queries are searchable and submit flushes the pending input", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const search = page.locator(input);
  await search.fill("M");
  await search.press("Enter");
  await expect(page).toHaveURL(/q=M$/);
  await expect(
    page.getByRole("button", { name: "Search: M ×", exact: true }),
  ).toBeVisible();
  await search.fill("A");
  await expect(page).toHaveURL(/q=A$/);
});

test("switching search slices and clearing restores the complete board just once", async ({
  page,
}) => {
  const files = requests(page);
  await page.goto("/?q=MIT");
  await expect(page.locator(results)).toBeVisible();
  const options = await page.locator("#applicant-filter").textContent();
  const search = page.locator(input);
  await search.fill("MIT Physics");
  await expect(page).toHaveURL(/q=MIT\+Physics/);
  await expect(
    page.locator(".active-filter-chip").filter({ hasText: "MIT Physics" }),
  ).toBeVisible();
  expectSearchFiles(files, 1);
  await search.fill("Accounting and Finance (MAccFin)");
  await expect(
    page.locator(
      '[data-programme-id="toronto-accounting-and-finance-maccfin"] .program-link',
    ),
  ).toHaveAttribute("href", /utoronto\.ca/);
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("frontend-start.json");
  expectSearchFiles(files, 2);
  await search.fill("");
  await expect(page).not.toHaveURL(/q=/);
  await expect(page.locator("#applicant-filter")).toHaveText(options);
  for (const file of ["frontend-start.json", "frontend-closed.json"])
    expect(files.filter((f) => f === file)).toHaveLength(1);
  await page.locator('.status-tab[data-status="all"]').click();
  await expect(page.locator(results)).toHaveAttribute("data-count", "200");
});

test("mismatched nested windows fall back without changing results or dates", async ({
  page,
}) => {
  await page.goto("/?q=MIT");
  await expect(page.locator(results)).toBeVisible();
  const counts = () =>
    page
      .locator(
        "#results-school-count, #results-window-count, .status-tab [id^=count-]",
      )
      .allTextContents();
  const original = await counts();
  const files = requests(page);
  await page.route(searchPattern, async (route) => {
    const payload = await (await route.fetch()).json();
    payload.windows.part = "search/other";
    await route.fulfill({ json: payload });
  });
  await page.reload();
  await expect(page.locator(results)).toBeVisible();
  expect(await counts()).toEqual(original);
  expect(files).toContain("frontend-start.json");
  expect(files).toContain("frontend-closed.json");
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("a late window partition cannot replace a newer search", async ({
  page,
}) => {
  await page.goto("/?q=MIT");
  await expect(page.locator(results)).toBeVisible();
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route(
    searchPattern,
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  const pending = page.waitForRequest(searchPattern);
  await page.locator(input).fill("Accounting and Finance (MAccFin)");
  const url = (await pending).url();
  await page.locator(input).fill("MIT Physics");
  await expect(page).toHaveURL(/q=MIT\+Physics/);
  const stale = page.waitForResponse(url);
  release();
  await (await stale).finished();
  await expect(page.locator(input)).toHaveValue("MIT Physics");
  await expect(
    page.locator(".active-filter-chip").filter({ hasText: "MIT Physics" }),
  ).toBeVisible();
});
