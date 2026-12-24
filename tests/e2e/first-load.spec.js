import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { decodeRecordBundle } from "../../web/frontend-data.js";
import { uclWindowRows } from "./ucl-windows.fixture.js";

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
  const release = await holdRequest(page, "frontend-index.json");
  await page.goto("/", { waitUntil: "commit" });
  await expect.poll(() => files).toContain("programme-translations.json");
  await expect(page.locator(".tracker-preview li").first()).toBeVisible();
  const schools = await page
    .locator("[data-preview-school]")
    .evaluateAll((rows) => rows.map((row) => row.dataset.previewSchool));
  const openCount = await page.locator("#count-open").textContent();
  expect(files).not.toContain("frontend-supplement.json");
  release();
  await expectReady(page);
  await expect(page.locator(".tracker-preview")).toHaveCount(0);
  await expect(page.locator("#count-open")).toHaveText(openCount);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    openCount,
  );
  // A school with just one open window has no expandable parent row.
  const actual = await page
    .locator('[data-status="open"] .window-card-row[data-university-id]')
    .evaluateAll((rows) => rows.map((row) => row.dataset.universityId));
  expect(actual.slice(0, schools.length)).toEqual(schools);
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  for (const file of ["frontend-index.json", "programme-translations.json"]) {
    expect(files.filter((name) => name === file)).toHaveLength(1);
  }
  expect(files).not.toContain("frontend-board.json");
  expect(files).not.toContain("frontend-supplement.json");
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("programs.json");
  expect(files).not.toContain("programme-index.json");
  expect(files).not.toContain("reviewed-deadlines.json");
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
  expect(files.filter((f) => f === "programme-index.json")).toHaveLength(1);
  expect(files.filter((f) => f === "reviewed-deadlines.json")).toHaveLength(1);
  expect(files).not.toContain("programme-translations.json");
});

test("only searches, school links and the full directory need the programme index", async ({
  page,
}) => {
  const files = trackData(page);
  for (const path of ["/?saved=1", "/?status=closed"]) {
    files.length = 0;
    await page.goto(path);
    await expectReady(page);
    expect(files).toContain("frontend-closed.json");
    expect(files).not.toContain("programs.json");
    expect(files).not.toContain("programme-index.json");
    expect(files).not.toContain("reviewed-deadlines.json");
  }
  const all = page.locator('.status-tab[data-status="all"]');
  await all.click();
  await expect(all).toHaveAttribute("aria-selected", "true");
  expect(files).not.toContain("programs.json");
  expect(files).toContain("programme-index.json");
  expect(files).toContain("reviewed-deadlines.json");
  for (const path of ["/?q=MIT", "/?university=university-of-oxford"]) {
    files.length = 0;
    await page.goto(path);
    await expectReady(page);
    expect(files).not.toContain("programs.json");
    expect(files).toContain("programme-index.json");
    expect(files).toContain("reviewed-deadlines.json");
  }
});

test("a saved calendar waits for all requested dates before exporting", async ({
  page,
}) => {
  const ids = [];
  for (const file of ["frontend-board", "frontend-supplement"]) {
    const { records } = await (
      await page.request.get(`/data/${file}.json`)
    ).json();
    const row = decodeRecordBundle(records, []).find(
      (r) => r.trustStatus === "current",
    );
    ids.push(row.id);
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
  await page.goto("/?dates=official", { waitUntil: "domcontentloaded" });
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
  const release = await holdRequest(page, "programme-index.json");
  const catalogue = page.waitForRequest("**/data/programme-index.json");
  await page.locator('.status-tab[data-status="all"]').click();
  await catalogue;
  const open = page.locator('.status-tab[data-status="open"]');
  await open.click();
  const loaded = page.waitForResponse("**/data/programme-index.json");
  release();
  await (await loaded).finished();
  await expect(open).toHaveAttribute("aria-selected", "true");
});

test("the official-only link defers extra dates and loads them just once", async ({
  page,
}) => {
  const files = trackData(page);
  await page.goto("/?dates=official");
  await expectReady(page);
  const dateType = page.locator("#date-type-filter");
  await expect(dateType).toHaveValue("official");
  expect(files).toContain("frontend-board.json");
  expect(files).not.toContain("frontend-index.json");
  expect(files).not.toContain("frontend-supplement.json");
  await page.locator("#active-filter-chips .active-filter-chip").click();
  await expect(dateType).toHaveValue("all");
  await expect(page).not.toHaveURL(/dates=/);
  await page.locator("#mobile-filter-toggle").click();
  await dateType.selectOption("estimated");
  await expect(page).toHaveURL(/dates=estimated/);
  await dateType.selectOption("official");
  await expect(page).toHaveURL(/dates=official/);
  await dateType.selectOption("all");
  await expect(page).not.toHaveURL(/dates=/);
  await dateType.selectOption("official");
  await page.locator(".clear-filter-button").click();
  await expect(dateType).toHaveValue("all");
  await expect(page).not.toHaveURL(/dates=/);
  expect(files.filter((f) => f === "frontend-supplement.json")).toHaveLength(1);
  expect(files).not.toContain("frontend-index.json");
});

test("mixed dates count a school once, retain source labels and reset after a reload", async ({
  page,
}) => {
  const files = trackData(page);
  await page.clock.setFixedTime(new Date("2026-10-26T12:00:00Z"));
  const kinds = ["official", "recurring", "predicted"];
  await page.route("**/data/frontend-index.json", async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    const index = payload.universities.findIndex(
      (u) => u.id === "ucl-university-college-london",
    );
    const dict = payload.records.dictionaries;
    const rows = uclWindowRows(index, dict).slice(0, 4);
    // Three sources overlap at the same school. Keep one unverified row out.
    kinds.forEach((kind, i) => {
      rows[i][12] = dict.statuses.indexOf(kind);
      rows[i][18] = dict.trustStatuses.indexOf("current");
    });
    payload.records.rows = rows;
    await route.fulfill({ response, json: payload });
  });
  const dateType = page.locator("#date-type-filter");
  const sections = page.locator('.application-group[data-status="open"]');
  async function expectMixed() {
    await expect(dateType).toHaveValue("all");
    await expect(sections).toHaveCount(3);
    for (const [i, kind] of kinds.entries()) {
      await expect(sections.nth(i)).toHaveAttribute("data-provenance", kind);
      await expect(sections.nth(i).locator(".group-heading h3")).toBeVisible();
    }
    await expect(page.locator("#count-open")).toHaveText("1");
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      "1",
    );
    await expect(page.locator("#results-window-count")).toHaveText("3 windows");
    await expect(page.locator("#results-source-note")).toHaveText(
      "Includes estimates",
    );
  }
  await page.goto("/");
  await expectMixed();
  await page.locator("#mobile-filter-toggle").click();
  await dateType.selectOption("recurring");
  await expect(page).toHaveURL(/dates=recurring/);
  await page.reload();
  await expectReady(page);
  await expect(dateType).toHaveValue("recurring");
  await expect(sections).toHaveCount(1);
  await expect(sections).toHaveAttribute("data-provenance", "recurring");
  await expect(page.locator("#results-source-note")).toBeHidden();
  await page.locator(".clear-filter-button").click();
  await expect(page).not.toHaveURL(/dates=/);
  await expectMixed();
  await page.reload();
  await expectMixed();
  await page.setViewportSize({ width: 390, height: 844 });
  for (const [source, label] of [
    ["recurring", "Recurring"],
    ["predicted", "Estimate"],
  ]) {
    const kind = page
      .locator(`[data-provenance="${source}"] .mobile-date-kind`)
      .first();
    await expect(kind).toBeVisible();
    await expect(kind).toContainText(label);
  }
  expect(files.filter((name) => name === "frontend-index.json")).toHaveLength(
    3,
  );
  expect(files).not.toContain("frontend-supplement.json");
  expect(files).not.toContain("frontend-board.json");
});
