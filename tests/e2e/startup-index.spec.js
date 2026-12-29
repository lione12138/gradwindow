import { expect, test } from "@playwright/test";
import { strict as assert } from "node:assert";
import { gzipSync } from "node:zlib";
import { unpackTrackerIndex } from "../../web/frontend-data.js";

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
    expect(size(packed)).toBeLessThan(
      (size(original) + (zh ? size(translations) : 0)) * 0.85,
    );
    const { index, labels, controls } = unpackTrackerIndex(packed);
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

test("a broken compact board retries the public index once and restores Chinese labels", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const urls = [];
  page.on("request", (r) => urls.push(new URL(r.url()).pathname));
  await page.route("**/data/frontend-start-zh.json", async (route) => {
    const payload = await (await route.fetch()).json();
    payload.records.columns[2].pop();
    await route.fulfill({ json: payload });
  });
  await page.goto("/");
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
  await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
});
