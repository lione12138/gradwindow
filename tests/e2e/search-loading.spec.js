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
test.beforeEach(async ({ page }) => {
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
});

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
  expect(files.filter((f) => f.startsWith("search/"))).toHaveLength(1);
  expect(files.filter((f) => f === "search-controls.json")).toHaveLength(1);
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
  await expect.poll(() => files).toContain("search-controls.json");
  await search.fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(mit);
  await search.fill("计算机科学");
  await expect.poll(() => snapshot(page)).toEqual(cs);
  await search.clear();
  await expect(page).not.toHaveURL(/q=/);
  await expect.poll(async () => (await snapshot(page)).rows).toEqual(home.rows);
  await expect(page.locator(results)).toHaveAttribute(
    "data-count",
    home.schools,
  );
  for (const prefix of ["search/", "search-windows/"])
    expect(files.some((file) => file.startsWith(prefix))).toBe(true);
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

test("a broken window file on the home board recovers all matching history", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  await page.route("**/data/search-windows/*.json", (route) => route.abort());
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
  const pattern = "**/data/search/*.json";
  await page.route(pattern, async (route) => {
    await gate;
    await route.continue();
  });
  const pending = page.waitForRequest(pattern);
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

test("a stale directory cannot associate dates with different schools", async ({
  page,
}) => {
  const expected = await fullSearch(page, "MIT");
  await page.route("**/data/search-controls.json", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.universityIds.reverse();
    await route.fulfill({ json: data });
  });
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  await page.locator(input).fill("MIT");
  await expect.poll(() => snapshot(page)).toEqual(expected);
  expect(files).toContain("frontend-closed.json");
});

test("a small school hint can be reused but never submits a partial word", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(results)).toBeVisible();
  const files = requests(page);
  const search = page.locator(input);
  const hint = page.waitForRequest("**/data/search/*.json");
  await search.pressSequentially("MI");
  await hint;
  await expect(page).not.toHaveURL(/q=MIT/);
  await search.press("T");
  await expect(page).toHaveURL(/q=MIT$/);
  for (const prefix of ["search/", "search-windows/"])
    expect(files.filter((file) => file.startsWith(prefix))).toHaveLength(1);
  expect(files).not.toContain("frontend-closed.json");
});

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
  expect(files.filter((f) => f.startsWith("search-windows/"))).toHaveLength(1);
  await search.fill("Accounting and Finance (MAccFin)");
  await expect(
    page.locator(
      '[data-programme-id="toronto-accounting-and-finance-maccfin"] .program-link',
    ),
  ).toHaveAttribute("href", /utoronto\.ca/);
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("frontend-start.json");
  expect(files.filter((f) => f.startsWith("search-windows/"))).toHaveLength(2);
  await search.fill("");
  await expect(page).not.toHaveURL(/q=/);
  await expect(page.locator("#applicant-filter")).toHaveText(options);
  for (const file of ["frontend-start.json", "frontend-closed.json"])
    expect(files.filter((f) => f === file)).toHaveLength(1);
  await page.locator('.status-tab[data-status="all"]').click();
  await expect(page.locator(results)).toHaveAttribute("data-count", "200");
});

test("missing window partitions fall back without changing results or dates", async ({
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
  await page.route("**/data/search-windows/*.json", (route) =>
    route.fulfill({
      json: {
        part: "search/other",
        count: 0,
        records: { rows: [] },
        labels: {},
      },
    }),
  );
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
    "**/data/search-windows/*.json",
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  const pending = page.waitForRequest("**/data/search-windows/*.json");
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
