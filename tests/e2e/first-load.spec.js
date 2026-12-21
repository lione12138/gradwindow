import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test.beforeEach(async ({ page }) => {
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
});

function trackData(page) {
  const files = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith("/data/")) files.push(pathname.slice(6));
  });
  return files;
}

async function holdRequest(page, file) {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  await page.route(`**/data/${file}`, async (route) => {
    await gate;
    await route.continue();
  });
  return release;
}

async function expectReady(page) {
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
}

test("Chinese translations load alongside the index", async ({ page }) => {
  const html = await (await page.request.get("/")).text();
  const date = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.setFixedTime(new Date(date + "T12:00:00"));
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const files = trackData(page);
  const release = await holdRequest(page, "frontend-board.json");
  await page.goto("/", { waitUntil: "commit" });
  await expect.poll(() => files).toContain("programme-translations.json");
  await expect(page.locator(".tracker-preview li").first()).toBeVisible();
  const schools = await page
    .locator("[data-preview-school]")
    .evaluateAll((rows) => rows.map((row) => row.dataset.previewSchool));
  expect(files).not.toContain("frontend-supplement.json");
  release();
  await expectReady(page);
  await expect(page.locator(".tracker-preview")).toHaveCount(0);
  // A school with just one open window has no expandable parent row.
  const actual = await page
    .locator(
      '[data-provenance="official"] .window-card-row[data-university-id]',
    )
    .evaluateAll((rows) => rows.map((row) => row.dataset.universityId));
  expect(actual.slice(0, schools.length)).toEqual(schools);
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  for (const file of ["frontend-board.json", "programme-translations.json"]) {
    expect(files.filter((name) => name === file)).toHaveLength(1);
  }
});

test("search and saved views share a pending history load", async ({
  page,
}) => {
  const files = trackData(page);
  const release = await holdRequest(page, "frontend-closed.json");
  await page.goto("/");
  await expectReady(page);
  expect(files).not.toContain("frontend-closed.json");
  const search = page.locator("#hero-search-input");
  await search.fill("MI");
  await expect.poll(() => files).toContain("frontend-closed.json");
  await search.fill("MIT");
  await expect(page).toHaveURL(/\?q=MIT/);
  await page.locator("#saved-status-tab").click();
  release();
  await expect(page.locator("#saved-status-tab")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(files.filter((f) => f === "frontend-closed.json")).toHaveLength(1);
  expect(files).not.toContain("programs.json");
  expect(files).not.toContain("reviewed-deadlines.json");
  expect(files).not.toContain("programme-translations.json");
});

test("the full directory alone needs programme data", async ({ page }) => {
  const files = trackData(page);
  for (const path of ["/?q=MIT", "/?saved=1", "/?status=closed"]) {
    files.length = 0;
    await page.goto(path);
    await expectReady(page);
    expect(files).toContain("frontend-closed.json");
    expect(files).not.toContain("programs.json");
    expect(files).not.toContain("reviewed-deadlines.json");
  }
  const all = page.locator('.status-tab[data-status="all"]');
  await all.click();
  await expect(all).toHaveAttribute("aria-selected", "true");
  expect(files).toContain("programs.json");
  expect(files).toContain("reviewed-deadlines.json");
});

test("a saved calendar waits for all requested dates before exporting", async ({
  page,
}) => {
  const ids = [];
  for (const file of ["frontend-board", "frontend-supplement"]) {
    const { records } = await (
      await page.request.get(`/data/${file}.json`)
    ).json();
    const row = records.rows.find(
      (r) => records.dictionaries.trustStatuses[r[18]] === "current",
    );
    ids.push(row[0]);
  }
  await page.addInitScript(
    (saved) =>
      localStorage.setItem(
        "gradwindow:favorites",
        JSON.stringify(saved.map((id) => "window:" + id)),
      ),
    ids,
  );
  const release = await holdRequest(page, "frontend-supplement.json");
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await expectReady(page);
  await page.locator("#mobile-filter-toggle").click();
  const download = page.waitForEvent("download");
  await page.locator("#export-favorites").click();
  release();
  const text = await readFile(await (await download).path(), "utf8");
  for (const id of ids) expect(text).toContain("UID:" + id + "@gradwindow");
});

test("a filtered URL skips the default preview while its history is loading", async ({
  page,
}) => {
  const release = await holdRequest(page, "frontend-closed.json");
  await page.goto("/?q=MIT", { waitUntil: "domcontentloaded" });
  await expect(page.locator(".tracker-preview")).toBeHidden();
  await expect(page.locator(".tracker-skeleton")).toBeVisible();
  release();
  await expectReady(page);
  await expect(page.locator(".tracker-loading")).toHaveCount(0);
});

test("failed history can be retried and a slow directory cannot reopen", async ({
  page,
}) => {
  await page.route("**/data/frontend-closed.json", (route) => route.abort(), {
    times: 1,
  });
  await page.goto("/");
  await expectReady(page);
  const saved = page.locator("#saved-status-tab");
  await saved.click();
  await expect(page.locator("#tracker-load-error")).toBeVisible();
  await saved.click();
  await expect(saved).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#tracker-load-error")).toBeHidden();
  const release = await holdRequest(page, "programs.json");
  const catalogue = page.waitForRequest("**/data/programs.json");
  await page.locator('.status-tab[data-status="all"]').click();
  await catalogue;
  const open = page.locator('.status-tab[data-status="open"]');
  await open.click();
  const loaded = page.waitForResponse("**/data/programs.json");
  release();
  await (await loaded).finished();
  await expect(open).toHaveAttribute("aria-selected", "true");
});

test("predictions are deferred and stay available across filters", async ({
  page,
}) => {
  const files = trackData(page);
  await page.goto("/");
  await expectReady(page);
  expect(files).not.toContain("frontend-supplement.json");
  await page.locator("#mobile-filter-toggle").click();
  await page.locator("#date-type-filter").selectOption("estimated");
  await expect(page).toHaveURL(/dates=estimated/);
  await page.locator("#date-type-filter").selectOption("official");
  await page.locator("#date-type-filter").selectOption("all");
  await expect(page).toHaveURL(/dates=all/);
  expect(files.filter((f) => f === "frontend-supplement.json")).toHaveLength(1);
});
