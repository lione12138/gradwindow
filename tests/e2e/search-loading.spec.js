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
  expect(files.filter((f) => f === "search-deadlines.json")).toHaveLength(1);
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("reviewed-deadlines.json");
  await page.locator(input).fill("M");
  await page.locator(input).fill("");
  await expect(page).not.toHaveURL(/q=/);
  expect(files).not.toContain("programme-search.json");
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
