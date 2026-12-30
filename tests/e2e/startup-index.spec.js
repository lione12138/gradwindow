import { expect, test } from "@playwright/test";
import { strict as assert } from "node:assert";
import { gzipSync } from "node:zlib";
import { unpackTrackerIndex } from "../../web/frontend-data.js";

async function pauseOnSnapshotDay(page) {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.install({ time: new Date(day + "T11:59:00") });
  await page.clock.pauseAt(new Date(day + "T12:00:00"));
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
}

async function stallModule(page, stallRetry = false) {
  const requests = [];
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route("**/app.js*", async (route) => {
    const retry = new URL(route.request().url()).searchParams.get("retry");
    requests.push(retry);
    if (!retry || stallRetry) await gate;
    await route.continue();
  });
  // The original module can block DOMContentLoaded even after a retry renders.
  await page.goto("/", { waitUntil: "commit" });
  await expect
    .poll(() => page.evaluate(() => document.readyState))
    .not.toBe("loading");
  await expect(page.locator(".tracker-preview a").first()).toBeVisible();
  await page.clock.fastForward(3999);
  expect(requests).toEqual([null]);
  await page.clock.fastForward(1);
  await expect.poll(() => requests).toEqual([null, "1"]);
  return { requests, release };
}

test("a late original module cannot initialize the recovered board twice", async ({
  page,
}) => {
  await pauseOnSnapshotDay(page);
  const startup = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/data/frontend-start")) startup.push(path);
  });
  const { requests, release } = await stallModule(page);
  try {
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      /\d+/,
    );
  } finally {
    release();
  }
  await page.waitForLoadState("domcontentloaded");
  await page.clock.fastForward(12000);
  await page.clock.resume();
  await page.locator("#language-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  await expect(page.locator("#tracker-load-error")).toBeHidden();
  expect(requests).toEqual([null, "1"]);
  expect(startup).toEqual([
    expect.stringMatching(/^\/data\/frontend-start-home-[0-9a-f]{12}\.json$/),
  ]);
});

test("a stalled compact index recovers without losing a search typed during preview", async ({
  page,
}) => {
  await pauseOnSnapshotDay(page);
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route(
    "**/data/frontend-start-home-*.json",
    async (route) => {
      await gate;
      await route.continue();
    },
    { times: 1 },
  );
  try {
    await page.goto("/", { waitUntil: "domcontentloaded" });
    const search = page.locator("#hero-search-input");
    await search.fill("MIT");
    await page.clock.fastForward(3999);
    await expect(page.locator(".tracker-preview a").first()).toBeVisible();
    await page.clock.fastForward(1);
    await expect(page).toHaveURL(/\?q=MIT$/);
    await expect(search).toHaveValue("MIT");
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      /[1-9]\d*/,
    );
    await expect(page.locator(".tracker-preview")).toHaveCount(0);
    await expect(page.locator("#tracker-load-error")).toBeHidden();
  } finally {
    release();
  }
});

for (const [lang, message] of [
  ["en", "Full list unavailable. Retry"],
  ["zh", "完整列表加载失败，点击重试"],
]) {
  test(`two stalled modules leave a usable preview and a retry link in ${lang}`, async ({
    page,
  }) => {
    await pauseOnSnapshotDay(page);
    await page.addInitScript(
      (value) => localStorage.setItem("gradwindow:language", value),
      lang,
    );
    const { requests, release } = await stallModule(page, true);
    try {
      const retry = page.getByRole("link", { name: message });
      await page.clock.fastForward(7999);
      await expect(retry).toBeHidden();
      await page.clock.fastForward(1);
      await expect(retry).toBeVisible();
      await expect(page.locator(".tracker-preview a").first()).toBeVisible();
      await expect(page.locator(".tracker-skeleton")).toHaveCount(0);
      await expect(page.locator("#application-groups")).not.toHaveAttribute(
        "aria-busy",
        "true",
      );
      expect(requests).toEqual([null, "1"]);
    } finally {
      release();
    }
  });
}

test("a stalled fallback on a filtered page offers a working retry without an unrelated preview", async ({
  page,
}) => {
  await pauseOnSnapshotDay(page);
  await page.route("**/data/frontend-start.json", (route) => route.abort());
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route("**/data/frontend-index.json", async (route) => {
    await gate;
    await route.continue();
  });
  const fallback = page.waitForRequest("**/data/frontend-index.json");
  await page.goto("/?ranking=the", { waitUntil: "domcontentloaded" });
  await fallback;
  const retry = page.getByRole("link", { name: "Retry", exact: true });
  try {
    await page.clock.fastForward(12000);
    await expect(retry).toBeVisible();
    await expect(page.locator(".tracker-preview")).toHaveCount(0);
  } finally {
    release();
  }
  await page.clock.resume();
  await retry.click();
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
  await expect(page.locator("#ranking-filter")).toHaveValue("the");
});

for (const recover of [true, false]) {
  test(`the main module retries once and ${recover ? "recovers" : "keeps a usable preview"}`, async ({
    page,
  }) => {
    const requests = [];
    const html = await (await page.request.get("/")).text();
    const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
    await page.clock.setFixedTime(new Date(day + "T12:00:00"));
    await page.route("**/app.js*", (route) => {
      const url = new URL(route.request().url());
      requests.push(url.searchParams.get("retry"));
      return recover && url.searchParams.has("retry")
        ? route.continue()
        : route.abort();
    });
    await page.goto("/");
    if (recover) {
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /\d+/,
      );
      await expect(page.locator("#tracker-load-error")).toBeHidden();
    } else {
      await expect(
        page.getByRole("link", { name: /Full list unavailable/ }),
      ).toBeVisible();
      await expect(page.locator(".tracker-preview a").first()).toBeVisible();
      await expect(page.locator(".tracker-skeleton")).toHaveCount(0);
    }
    expect(requests).toEqual([null, "1"]);
  });
}

test("only the inlined board omits styles reserved for other pages", async ({
  request,
}) => {
  const html = await (await request.get("/")).text();
  const shared = await (await request.get("/styles.css")).text();
  const inline = html.match(/<style>([\s\S]*?)<\/style>/)?.[1];
  expect(inline).toBeTruthy();
  for (const selector of [
    "article.business-school",
    ".calendar-list-item.deadline",
    ".admin-table-card",
    ".calendar-page .calendar-page-panel",
    ".static-page",
    ".medical-page",
    ".support-nav",
    ".mini-card-rank strong",
    ".orbit-two",
    ".trust-strip span",
    ".workflow-steps span",
    ".hero-metric-card.urgent strong",
    ".undergraduate-board",
    ".business-table .business-programme-row .program-link",
  ]) {
    expect(shared).toContain(selector);
    expect(inline).not.toContain(selector);
  }
  for (const selector of [
    ".tracker-preview",
    ".application-group[data-provenance]:not(:first-child)",
    ".calendar-menu-options",
    ".account-calendar-grid",
    ".review-drawer",
    ".window-detail-evidence",
    ".seo-discovery",
    ".masters-page .university-table .review-button",
  ])
    expect(inline).toContain(selector);
});

test("both compact indexes restore every field in the public board", async ({
  request,
}) => {
  const get = async (name) =>
    (await request.get("/data/" + name + ".json")).json();
  const original = await get("frontend-index");
  const expected = await get("search-controls");
  const translations = (await get("programme-translations")).translations;
  const size = (value) => gzipSync(JSON.stringify(value)).length;
  for (const zh of [false, true]) {
    const packed = await get(zh ? "frontend-start-zh" : "frontend-start");
    const { rankingCounts, ...legacy } = packed;
    legacy.records = { ...packed.records, version: 6 };
    legacy.rankings = original.rankings;
    assert.equal(packed.records.version, 7);
    assert.ok(rankingCounts);
    assert.ok(size(packed) < size(legacy));
    expect(size(packed)).toBeLessThan(
      (size(original) + (zh ? size(translations) : 0)) * 0.85,
    );
    const { index, labels, controls } = unpackTrackerIndex(packed);
    assert.deepEqual(unpackTrackerIndex(legacy), { index, labels, controls });
    assert.deepEqual(index, original);
    assert.deepEqual(controls, expected);
    if (zh) {
      assert.deepEqual(
        Object.keys(labels).sort(),
        Object.keys(translations).sort(),
      );
      for (const [id, entry] of Object.entries(translations)) {
        const label = labels[id];
        assert.equal(label?.zh ?? label, entry.zh ?? entry, id);
        assert.deepEqual(label.aliasesZh ?? [], entry.aliasesZh ?? [], id);
      }
    } else expect(labels).toBeUndefined();
  }
});

test("incomplete or invalid ranking references reject the compact index", async ({
  request,
}) => {
  const packed = await (await request.get("/data/frontend-start.json")).json();
  const change = (mutate) => {
    const copy = structuredClone(packed);
    mutate(copy, copy.rankings.rankings.the.rows);
    assert.throws(() => unpackTrackerIndex(copy));
  };
  change((copy) => delete copy.rankingCounts);
  change((copy) => delete copy.rankings.rankings.the);
  change((copy) => (copy.records.version = 6));
  change((copy) => (copy.records.version = 8));
  change((_, rows) => rows.pop());
  change((copy, rows) => (rows[0][0] = copy.universities.length));
  change((_, rows) => rows[0][2].push("missingField"));
});

test("legacy and broken search menus leave the startup data intact", async ({
  request,
}) => {
  const packed = await (
    await request.get("/data/frontend-start-zh.json")
  ).json();
  const { searchControls: menu, ...legacy } = packed;
  const baseline = unpackTrackerIndex(legacy);
  expect(baseline.controls).toBeUndefined();
  for (const searchControls of [
    { ...menu, version: 0 },
    { ...menu, universityIds: [...menu.universityIds].reverse() },
    { ...menu, deadlineFilters: menu.deadlineFilters.slice(1) },
    { ...menu, options: [[-1, 0, 0, 0], ...menu.options.slice(1)] },
    { ...menu, extra: null },
  ])
    assert.deepEqual(
      unpackTrackerIndex({ ...legacy, searchControls }),
      baseline,
    );
});

for (const [name, file, path] of [
  ["home", "frontend-start-home-*.json", "/"],
  ["compact", "frontend-start-zh.json", "/?ranking=the"],
]) {
  test(`a broken ${name} board retries the public index once and restores Chinese labels`, async ({
    page,
  }) => {
    await pauseOnSnapshotDay(page);
    await page.addInitScript(() =>
      localStorage.setItem("gradwindow:language", "zh"),
    );
    const urls = [];
    page.on("request", (r) => urls.push(new URL(r.url()).pathname));
    await page.route(`**/data/${file}`, async (route) => {
      const payload = await (await route.fetch()).json();
      payload.records.columns[2].pop();
      await route.fulfill({ json: payload });
    });
    await page.goto(path);
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      /\d+/,
    );
    await expect
      .poll(
        () =>
          urls.filter((url) => url === "/data/programme-translations.json")
            .length,
      )
      .toBe(1);
    expect(
      urls.filter((url) => url === "/data/frontend-index.json"),
    ).toHaveLength(1);
    expect(
      urls.filter((url) => url.startsWith("/data/frontend-start")),
    ).toHaveLength(1);
    await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
  });
}
