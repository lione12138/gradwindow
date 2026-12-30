import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { decodeProgrammeSearch } from "../../web/frontend-data.js";
import { setProgrammeTranslations } from "../../web/localization.js";
import { findProgrammes, indexProgrammes } from "../../web/programme-search.js";

async function data(file) {
  return JSON.parse(await readFile("site/data/" + file + ".json", "utf8"));
}

test("empty queries skip school alias normalization until a search", () => {
  let reads = 0;
  const school = {
    id: "example",
    get school() {
      reads++;
      return "Test University";
    },
  };
  const search = (q) => findProgrammes([school], new Map(), q, new WeakMap());
  expect(search("  ").schoolMatches.has(school.id)).toBe(true);
  expect(reads).toBe(0);
  expect(search("test").schoolMatches.has(school.id)).toBe(true);
  expect(reads).toBeGreaterThan(0);
});

test("partial searches preserve school, programme, linked scope and deadline matches", async ({
  page,
}) => {
  const queries = [
    "MIT",
    "ＭＩＴ",
    "Computer Science",
    "Toronto Accounting and Finance (MAccFin)",
    "Cambridge Advanced Computer Science",
    "Research & Development",
    "Social Data Science",
    "accounting-and-finance-maccfin",
    "哈萨克斯坦校区",
    "社会数据科学",
    "计算机科学",
    "麻省理工",
    "多伦多",
    "no-result-zzz",
  ];
  await page.goto("/");
  const paths = await page.evaluate(
    (qs) => qs.map((q) => window.gradwindowSearchPart(q)),
    queries,
  );
  expect(paths.filter(Boolean).length).toBeGreaterThanOrEqual(10);
  const { universities } = await data("frontend-index");
  const all = indexProgrammes(
    decodeProgrammeSearch(await data("programme-search")),
  );
  const { deadlines } = await data("reviewed-deadlines");
  const translations = await data("programme-translations");
  for (const lang of [{}, translations]) {
    setProgrammeTranslations(lang);
    const cache = new WeakMap();
    for (const [i, part] of paths.entries()) {
      if (!part) continue;
      const payload = await data(part);
      expect(payload.part).toBe(part);
      const subset = decodeProgrammeSearch(payload);
      const match = (index) =>
        findProgrammes(universities, index, queries[i], cache);
      const actual = match(indexProgrammes(subset));
      expect(actual, queries[i]).toEqual(match(all));
      const ids = new Set(subset.map((p) => p.id));
      const expected = deadlines
        .filter((d) => ids.has(d.programmeId))
        .map(({ evidence: _e, reviewedBy: _r, opensAt: _o, ...d }) => d);
      const byId = (a, b) => a.id.localeCompare(b.id);
      expect(payload.deadlines.sort(byId)).toEqual(expected.sort(byId));
    }
  }
  setProgrammeTranslations({});
});

test("editing a partial result and clearing the query restores the entire directory", async ({
  page,
}) => {
  const query = page.locator("#hero-search-input");
  const count = page.locator("#results-school-count");
  await page.goto("/?status=all&q=MIT");
  await expect(count).toHaveAttribute("data-count", /\d+/);
  const selected = await page.locator("#applicant-filter").textContent();
  await query.fill("Accounting and Finance (MAccFin)");
  await expect(
    page.locator(
      '[data-programme-id="toronto-accounting-and-finance-maccfin"] .program-link',
    ),
  ).toHaveAttribute("href", /utoronto\.ca/);
  await query.fill("");
  await expect(count).toHaveAttribute("data-count", "200");
  await expect(page.locator("#applicant-filter")).toHaveText(selected);
});

test("clearing a filtered search restores the correct deadline tab count", async ({
  page,
}) => {
  await page.goto("/?dates=official&q=MIT");
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
  await page.locator("#hero-search-input").fill("");
  const tab = page.locator("#count-deadlines");
  const count = await tab.textContent();
  await page.locator('.status-tab[data-status="deadlines"]').click();
  await expect(page.locator("body")).toHaveAttribute(
    "data-view-status",
    "deadlines",
  );
  await expect(tab).toHaveText(count);
});

test("a mismatched partition falls back without losing a programme", async ({
  page,
}) => {
  await page.route("**/data/search/*.json", (route) =>
    route.fulfill({
      json: {
        part: "search/wrong",
        version: 1,
        count: 0,
        schools: {},
        deadlines: [],
      },
    }),
  );
  await page.goto("/?q=Accounting+and+Finance+%28MAccFin%29");
  await expect(
    page.locator(
      '[data-programme-id="toronto-accounting-and-finance-maccfin"] .program-link',
    ),
  ).toHaveAttribute("href", /utoronto\.ca/);
  await expect(page.locator("#tracker-load-error")).toBeHidden();
});
