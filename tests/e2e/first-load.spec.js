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

test("the Chinese board includes translations in its single index", async ({
  page,
}) => {
  const html = await (await page.request.get("/")).text();
  const date = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.setFixedTime(new Date(date + "T12:00:00"));
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const files = trackData(page);
  const release = await holdRequest(page, "frontend-start-zh.json");
  await page.goto("/", { waitUntil: "commit" });
  await expect.poll(() => files).toContain("frontend-start-zh.json");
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
  expect(
    files.filter((name) => name === "frontend-start-zh.json"),
  ).toHaveLength(1);
  expect(files).not.toContain("frontend-start.json");
  expect(files).not.toContain("frontend-index.json");
  expect(files).not.toContain("programme-translations.json");
  expect(files).not.toContain("frontend-board.json");
  expect(files).not.toContain("frontend-supplement.json");
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("programs.json");
  expect(files).not.toContain("programme-index.json");
  expect(files).not.toContain("reviewed-deadlines.json");
});

async function useSnapshotDay(page, offset) {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  const date = new Date(day + "T12:00:00");
  date.setDate(date.getDate() + offset);
  await page.clock.setFixedTime(date);
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
}

test("tomorrow's local preview links work before scripts and typed searches survive startup", async ({
  page,
}) => {
  await useSnapshotDay(page, 1);
  await page.setViewportSize({ width: 390, height: 844 });
  let resume;
  const gate = new Promise((resolve) => (resume = resolve));
  await page.route("**/app.js*", async (route) => {
    await gate;
    await route.continue();
  });
  await page.goto("/", { waitUntil: "commit" });
  const first = page.locator(".tracker-preview a").first();
  await expect(first).toBeVisible();
  const href = await first.getAttribute("href");
  expect(href).toMatch(/^\.\/university\/[a-z0-9-]+\/$/);
  expect((await page.request.get(href)).ok()).toBeTruthy();
  await expect(first.locator("time")).toBeVisible();
  const search = page.locator("#hero-search-input");
  await expect(search).toHaveAttribute("placeholder", "搜索学校或硕士项目");
  await search.fill("MIT");
  resume();
  await expectReady(page);
  await expect(page).toHaveURL(/\?q=MIT/);
  await expect(search).toHaveValue("MIT");
  await expect(page.locator(".tracker-preview")).toHaveCount(0);
});

test("the next local day's counts match the board even if translations are slow", async ({
  page,
}) => {
  await useSnapshotDay(page, 1);
  await page.route("**/data/frontend-start-zh.json", (route) => route.abort());
  const index = await holdRequest(page, "frontend-index.json");
  const names = await holdRequest(page, "programme-translations.json");
  await page.goto("/", { waitUntil: "commit" });
  await expect(page.locator(".tracker-preview a").first()).toBeVisible();
  const count = await page.locator("#count-open").textContent();
  const windows = await page.locator("#results-window-count").innerText();
  index();
  await expectReady(page);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    count,
  );
  await expect(page.locator("#results-window-count")).toHaveText(windows);
  names();
});

test("an unavailable index keeps dated school links and allows retry", async ({
  page,
}) => {
  await useSnapshotDay(page, 0);
  await page.route("**/data/frontend-start-zh.json", (route) => route.abort());
  await page.route("**/data/frontend-index.json", (route) => route.abort());
  await page.goto("/");
  const retry = page.getByRole("link", { name: "重新加载" });
  await expect(retry).toBeVisible();
  await expect(page.locator(".tracker-preview a").first()).toBeVisible();
  await page.unroute("**/data/frontend-index.json");
  await retry.click();
  await expectReady(page);
  await expect(page.locator(".tracker-preview")).toHaveCount(0);
});

test("readers behind the build date recover locally open records from history", async ({
  page,
}) => {
  await useSnapshotDay(page, -1);
  const history = await holdRequest(page, "frontend-closed.json");
  const files = trackData(page);
  await page.goto("/", { waitUntil: "commit" });
  await expect.poll(() => files).toContain("frontend-closed.json");
  await expect(page.locator(".tracker-preview a").first()).toBeVisible();
  const count = await page.locator("#count-open").textContent();
  history();
  await expectReady(page);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    count,
  );
});

test("an expired preview stays hidden", async ({ page }) => {
  await useSnapshotDay(page, 5);
  const release = await holdRequest(page, "frontend-start-zh.json");
  await page.goto("/", { waitUntil: "commit" });
  await expect(page.locator(".tracker-skeleton")).toBeVisible();
  await expect(page.locator(".tracker-preview")).toBeHidden();
  release();
  await expectReady(page);
});

test("search defers complete history until the saved view opens", async ({
  page,
}) => {
  const files = trackData(page);
  const release = await holdRequest(page, "frontend-closed.json");
  await page.goto("/");
  await expectReady(page);
  expect(files).not.toContain("frontend-closed.json");
  const search = page.locator("#hero-search-input");
  await search.fill("MI");
  await search.fill("MIT");
  await expect(page).toHaveURL(/\?q=MIT/);
  expect(files).not.toContain("search-controls.json");
  // The saved view needs the full catalogue, typing a school does not.
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("reviewed-deadlines.json");
  expect(files).not.toContain("frontend-closed.json");
  await page.locator("#saved-status-tab").click();
  await expect.poll(() => files).toContain("frontend-closed.json");
  release();
  await expect(page.locator("#saved-status-tab")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(files.filter((f) => f === "frontend-closed.json")).toHaveLength(1);
  expect(files).not.toContain("programs.json");
  expect(files.filter((f) => f === "programme-search.json")).toHaveLength(1);
  expect(files).not.toContain("programme-index.json");
  expect(files.filter((f) => f === "reviewed-deadlines.json")).toHaveLength(1);
  expect(files).not.toContain("programme-translations.json");
});

test("global searches and the directory use the compact index", async ({
  page,
}) => {
  const files = trackData(page);
  for (const path of ["/?saved=1", "/?status=closed"]) {
    files.length = 0;
    await page.goto(path);
    await expectReady(page);
    expect(files).toContain("frontend-closed.json");
    expect(files).not.toContain("programs.json");
    expect(files).not.toContain("programme-search.json");
    expect(files).not.toContain("programme-index.json");
    expect(files).not.toContain("reviewed-deadlines.json");
  }
  const all = page.locator('.status-tab[data-status="all"]');
  await all.click();
  await expect(all).toHaveAttribute("aria-selected", "true");
  expect(files).not.toContain("programs.json");
  expect(files).toContain("programme-search.json");
  expect(files).not.toContain("programme-index.json");
  expect(files).toContain("reviewed-deadlines.json");
  files.length = 0;
  await page.goto("/?q=MIT");
  await expectReady(page);
  expect(files).toContain("search-board.json");
  expect(files.filter((f) => f.startsWith("search-windows/"))).toHaveLength(0);
  expect(files).not.toContain("frontend-start.json");
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("programs.json");
  expect(files).not.toContain("programme-search.json");
  expect(
    files.filter((name) => /^search\/[a-f0-9]+-\d+\.json$/.test(name)),
  ).toHaveLength(1);
  expect(files).not.toContain("search-deadlines.json");
  expect(files).not.toContain("programme-index.json");
  expect(files).not.toContain("reviewed-deadlines.json");
  await page.locator('.status-tab[data-status="deadlines"]').click();
  await expect(page.locator("body")).toHaveAttribute(
    "data-view-status",
    "deadlines",
  );
  expect(files).toContain("reviewed-deadlines.json");
});

const torontoQuery = "/?q=Accounting+and+Finance+%28MAccFin%29";
const torontoFile = "catalogue/university-of-toronto.json";
const torontoRow =
  '[data-programme-id="toronto-accounting-and-finance-maccfin"]';

test("late programme links cannot replace a newer search or reopen a collapsed group", async ({
  page,
}) => {
  const files = trackData(page);
  const release = await holdRequest(page, torontoFile);
  await page.goto(torontoQuery, { waitUntil: "commit" });
  await expect.poll(() => files).toContain(torontoFile);
  const toggle = page.locator(
    '[data-group-key="catalogue:university-of-toronto"] .university-group-toggle',
  );
  await toggle.click();
  const loaded = page.waitForResponse("**/data/" + torontoFile);
  release();
  await (await loaded).finished();
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(page.locator(torontoRow)).toHaveCount(0);
  await toggle.click();
  await expect(page.locator(torontoRow + " .program-link")).toHaveAttribute(
    "href",
    /utoronto\.ca/,
  );
  await page.locator("#hero-search-input").fill("MIT");
  await expect(page).toHaveURL(/q=MIT/);
  await expect(page.locator(torontoRow)).toHaveCount(0);
  expect(files.filter((f) => f === torontoFile)).toHaveLength(1);
  expect(files).not.toContain("programme-index.json");
});

test("a missing search index or outdated programme links fall back to verified catalogue rows", async ({
  page,
}) => {
  for (const file of ["programme-search.json", torontoFile]) {
    const files = trackData(page);
    if (file === "programme-search.json") {
      // The initial board and the catalogue now share the same file. Keep
      // it unavailable even if the catalogue retries after a failed fetch.
      await page.route("**/data/search/*.json", (route) =>
        route.fulfill({ status: 404 }),
      );
    }
    await page.route(
      "**/data/" + file,
      async (route) => {
        if (file === "programme-search.json")
          return route.fulfill({ status: 404 });
        const response = await route.fetch();
        const payload = await response.json();
        const row = payload.rows.find(
          (r) => r[0] === "toronto-accounting-and-finance-maccfin",
        );
        row[2] = "A different programme";
        payload.urls[row[5]] = "https://example.org/wrong";
        await route.fulfill({ response, json: payload });
      },
      { times: 1 },
    );
    await page.goto(torontoQuery);
    await expect(page.locator(torontoRow + " .program-link")).toHaveAttribute(
      "href",
      /utoronto\.ca/,
    );
    expect(files.filter((f) => f === "programme-index.json")).toHaveLength(1);
    if (file === "programme-search.json")
      await page.unroute("**/data/search/*.json");
    await expect(page.locator("#tracker-load-error")).toBeHidden();
  }
});

test("a school link loads only its catalogue and can broaden to other schools", async ({
  page,
}) => {
  const files = trackData(page);
  const school = "catalogue/university-of-oxford.json";
  const release = await holdRequest(page, "frontend-start.json");
  await page.goto("/?university=university-of-oxford&q=Computer+Science", {
    waitUntil: "commit",
  });
  await expect.poll(() => files).toContain(school);
  await expect.poll(() => files).toContain("reviewed-deadlines.json");
  release();
  await expectReady(page);
  expect(files.filter((name) => name === school)).toHaveLength(1);
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("programme-index.json");
  const chip = page
    .locator(".active-filter-chip")
    .filter({ hasText: "University of Oxford" });
  await chip.click();
  await expect(page).not.toHaveURL(/university=/);
  await expect(page.locator("#results-school-count")).not.toHaveAttribute(
    "data-count",
    "1",
  );
  expect(files).not.toContain("programme-index.json");
  expect(files.filter((name) => name === "programme-search.json")).toHaveLength(
    1,
  );
});

test("a failed expansion retains the school filter and can be retried", async ({
  page,
}) => {
  await page.goto(
    "/?university=university-of-oxford&status=all&q=Computer+Science",
  );
  await expectReady(page);
  const chip = page
    .locator(".active-filter-chip")
    .filter({ hasText: "University of Oxford" });
  await page.route(
    /\/data\/programme-(search|index)\.json$/,
    (route) => route.fulfill({ status: 503 }),
    { times: 2 },
  );
  await chip.click();
  await expect(page.locator("#tracker-load-error")).toBeVisible();
  await expect(page).toHaveURL(/university=university-of-oxford/);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    "1",
  );
  await chip.click();
  await expect(page).not.toHaveURL(/university=/);
  await expect(page.locator("#tracker-load-error")).toBeHidden();
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /^[2-9]$|^\d{2,}$/,
  );
});

test("the full catalogue covers unavailable and mismatched school files", async ({
  page,
}) => {
  const files = trackData(page);
  for (const mode of ["missing", "wrong-school"]) {
    files.length = 0;
    await page.route(
      "**/data/catalogue/university-of-oxford.json",
      async (route) => {
        if (mode === "missing") return route.fulfill({ status: 404 });
        const response = await page.request.get(
          "/data/catalogue/university-of-reading.json",
        );
        return route.fulfill({ response });
      },
      { times: 1 },
    );
    await page.goto(
      "/?university=university-of-oxford&status=all&q=Computer+Science",
    );
    await expectReady(page);
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      "1",
    );
    expect(files).toContain("programme-index.json");
    await expect(page.locator("#tracker-load-error")).toBeHidden();
  }
});

test("a school deadline link skips unused history and programme catalogues", async ({
  page,
}) => {
  const files = trackData(page);
  await page.goto(
    "/?university=university-of-bristol&status=deadlines&q=Immersive+Arts",
  );
  await expectReady(page);
  expect(
    files.filter((name) => name === "reviewed-deadlines.json"),
  ).toHaveLength(1);
  expect(files).not.toContain("frontend-closed.json");
  expect(files).not.toContain("programme-index.json");
  expect(files).not.toContain("catalogue/university-of-bristol.json");
  expect(files).not.toContain("programme-search.json");
});

test("an English interface gets Chinese query terms in the window partition", async ({
  page,
}) => {
  const files = trackData(page);
  const release = await holdRequest(page, "search-board.json");
  await page.goto("/?q=" + encodeURIComponent("计算机科学"), {
    waitUntil: "commit",
  });
  await expect
    .poll(() => files.some((f) => f.startsWith("search/")))
    .toBe(true);
  release();
  await expectReady(page);
  expect(files).not.toContain("programme-translations.json");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("mobile search reserves the filter row and keeps lower sections below the fold", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const release = await holdRequest(page, "search-board.json");
  await page.goto("/?q=" + encodeURIComponent("计算机科学"), {
    waitUntil: "commit",
  });
  await expect(page.locator(".tracker-skeleton")).toBeVisible();
  const results = page.locator("#application-groups");
  const top = (await results.boundingBox()).y;
  await expect(page.locator(".seo-discovery")).not.toBeInViewport();
  release();
  await expectReady(page);
  await expect(page.locator(".tracker-loading")).toHaveCount(0);
  expect(Math.abs((await results.boundingBox()).y - top)).toBeLessThan(8);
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
  const release = await holdRequest(page, "search-board.json");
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
  const release = await holdRequest(page, "programme-search.json");
  const catalogue = page.waitForRequest("**/data/programme-search.json");
  await page.locator('.status-tab[data-status="all"]').click();
  await catalogue;
  const open = page.locator('.status-tab[data-status="open"]');
  await open.click();
  const loaded = page.waitForResponse("**/data/programme-search.json");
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
  expect(files).not.toContain("frontend-start.json");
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
  // These synthetic rows exercise the public index fallback.
  await page.route("**/data/frontend-start*.json", (route) => route.abort());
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
