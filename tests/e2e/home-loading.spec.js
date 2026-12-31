import { expect, test } from "@playwright/test";
import { unpackHomeBoard } from "../../web/frontend-data.js";

async function openHome(page, offset = 0) {
  const html = await (await page.request.get("/")).text();
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  const clock = new Date(day + "T12:00:00");
  clock.setDate(clock.getDate() + offset);
  await page.clock.setFixedTime(clock);
  const files = [];
  page.on("request", (r) => {
    const path = new URL(r.url()).pathname;
    if (path.startsWith("/data/")) files.push(path.slice(6));
  });
  const startup = page.waitForResponse("**/data/frontend-start-home-*.json");
  await page.goto("/");
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /^[1-9]/,
  );
  // Inspect the existing response without downloading an extra file. Group
  // membership can change at the next refresh or on the next local day.
  const payload = await (await startup).json();
  const { board } = unpackHomeBoard(payload, payload.version, day);
  const counts = new Map();
  for (const row of board.rows) {
    const key = `open:${row.dataStatus}:university:${row.universityId}`;
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const parents = page.locator(".university-group-parent");
  const keys = await parents.evaluateAll((rows) =>
    rows.map((row) => row.dataset.groupKey),
  );
  const inline = keys.find((key) => counts.get(key) >= 2);
  const deferred = keys.find((key) => !counts.has(key));
  return {
    files,
    first: parents.first(),
    inline: page.locator(`[data-group-key="${inline}"]`),
    deferred: page.locator(`[data-group-key="${deferred}"]`),
  };
}

for (const [mode, requests] of [
  ["inline", 0],
  ["deferred", 1],
]) {
  test(`the first ${mode} school expands with ${requests} detail requests and reuses the same rows`, async ({
    page,
  }) => {
    const { files, [mode]: first } = await openHome(page);
    const version = await page
      .locator("html")
      .getAttribute("data-home-version");
    expect(files).toEqual([`frontend-start-home-${version}.json`]);
    const link = first.locator(".school-link");
    const href = await link.getAttribute("href");
    expect(href).toMatch(/^https?:\/\//);
    const toggle = first.locator(".university-group-toggle");
    const children = page.locator(".university-group-child");
    let original;
    for (const state of ["expanded", "collapsed", "expanded"]) {
      await toggle.click();
      await expect(first).toHaveAttribute("data-group-state", state);
      await expect(link).toHaveAttribute("href", href);
      if (state === "collapsed") await expect(children).toHaveCount(0);
      else {
        await expect(children.first()).toBeVisible();
        const rows = await children.allTextContents();
        if (original) expect(rows).toEqual(original);
        original = rows;
      }
    }
    expect(files.filter((f) => f.startsWith("home/"))).toHaveLength(requests);
    expect(files).not.toContain("frontend-start.json");
    expect(files).not.toContain("frontend-index.json");
  });
}

test("a mismatched school file falls back to the full index before exposing rounds", async ({
  page,
}) => {
  await page.route("**/data/home/*.json", async (route) => {
    const response = await route.fetch();
    const file = await response.json();
    await route.fulfill({ json: { ...file, version: "different" } });
  });
  const { files, deferred: first } = await openHome(page);
  await first.locator(".university-group-toggle").click();
  await expect(first).toHaveAttribute("data-group-state", "expanded");
  await expect(page.locator(".university-group-child").first()).toBeVisible();
  expect(files.filter((f) => f === "frontend-start.json")).toHaveLength(1);
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("a failed school expansion leaves the board usable and the retry restores details", async ({
  page,
}) => {
  let failed = true;
  await page.route("**/data/home/*.json", (route) =>
    failed ? route.abort() : route.continue(),
  );
  for (const file of ["frontend-start", "frontend-index"]) {
    await page.route("**/data/" + file + ".json", (route) => route.abort());
  }
  const { deferred: first } = await openHome(page);
  await first.locator(".university-group-toggle").click();
  const notice = page.locator("#tracker-load-error");
  await expect(notice).toBeVisible();
  await expect(first).toHaveAttribute("data-group-state", "collapsed");
  failed = false;
  await notice.getByRole("button").click();
  await expect(first).toHaveAttribute("data-group-state", "expanded");
  await expect(notice).toBeHidden();
});

test("collapsing a pending expansion wins even when its file arrives late", async ({
  page,
}) => {
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  await page.route("**/data/home/*.json", async (route) => {
    await gate;
    await route.continue();
  });
  const { deferred: first } = await openHome(page);
  const toggle = first.locator(".university-group-toggle");
  const board = page.locator("#application-groups");
  const requested = page.waitForRequest("**/data/home/*.json");
  const finished = page.waitForResponse("**/data/home/*.json");
  try {
    await toggle.click();
    await requested;
    await expect(board).toHaveAttribute("aria-busy", "true");
    await toggle.click();
    await expect(board).not.toHaveAttribute("aria-busy", "true");
  } finally {
    release();
  }
  await (await finished).finished();
  await expect(first).toHaveAttribute("data-group-state", "collapsed");
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});

test("a restored page reports a new generation without replacing the current selection", async ({
  page,
}) => {
  await page.route("**/data/home-version.json", (route) =>
    route.fulfill({ json: { version: "000000000000" } }),
  );
  const { first } = await openHome(page);
  await first.locator(".university-group-toggle").click();
  await expect(first).toHaveAttribute("data-group-state", "expanded");
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    ),
  );
  await expect(page.locator("#board-update")).toBeVisible();
  await expect(first).toHaveAttribute("data-group-state", "expanded");
});

test("open days and school links match the full board through the local preview boundary", async ({
  page,
}) => {
  const { files } = await openHome(page, 2);
  expect(files.some((f) => f.startsWith("frontend-start-home-"))).toBe(true);
  const snapshot = () =>
    page
      .locator("#application-groups")
      .evaluate((root) => [
        root.innerText,
        [...root.querySelectorAll("a")].map((a) => a.getAttribute("href")),
        [...document.querySelectorAll('[id^="count-"]')].map(
          (el) => el.textContent,
        ),
        [
          ...document.querySelectorAll(
            "#intake-filter option, #applicant-filter option",
          ),
        ].map((option) => [option.value, option.textContent, option.selected]),
      ]);
  const actual = await snapshot();
  await page.goto("/?status=open");
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /^[1-9]/,
  );
  expect(files).toContain("frontend-start.json");
  expect(await snapshot()).toEqual(actual);
});
