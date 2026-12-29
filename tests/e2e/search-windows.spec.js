import { test } from "@playwright/test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import {
  decodeProgrammeSearch,
  decodeRecordBundle,
  unpackSearchBoard,
} from "../../web/frontend-data.js";
import {
  programmeSearchText,
  setProgrammeTranslations,
} from "../../web/localization.js";
import {
  findProgrammes,
  indexProgrammes,
  windowSearchText,
} from "../../web/programme-search.js";

async function data(file) {
  return JSON.parse(await readFile("site/data/" + file + ".json", "utf8"));
}

// Match before geography, ranking or time filters so this also covers schools
// outside the default view, quarantined records and all historical cycles.
function matcher(universities, courses, rows, translations) {
  setProgrammeTranslations({ translations });
  const index = indexProgrammes(courses);
  const paused = new Set(
    courses.filter((p) => p.admissionStatus === "paused").map((p) => p.id),
  );
  const cache = new WeakMap();
  const texts = rows.map(windowSearchText);
  return (query) => {
    const { scopes } = findProgrammes(universities, index, query, cache);
    const needle = programmeSearchText(query);
    return rows.filter(
      (r, i) =>
        !paused.has(r.scopeId) &&
        (texts[i].includes(needle) ||
          scopes.get(r.universityId)?.has(r.scopeId)),
    );
  };
}

test("search windows preserve full board matches, order and translations", async ({
  page,
}) => {
  const routed = [
    "MIT",
    "NUS",
    "UCL",
    "Data Science",
    "Columbia",
    "哥大",
    "麻省理工",
    "新加坡国立大学",
    "武汉大学",
    "匹兹堡大学",
    "University of Science and Technology of China",
    "Engineering",
  ];
  const queries = [
    ...routed,
    "ＭＩＴ",
    "Computer Science",
    "Cambridge Advanced Computer Science",
    "UCL Physics",
    "Research & Development",
    "Architecture",
    "Toronto Accounting and Finance (MAccFin)",
    "计算机科学",
    "燕京学堂",
    "供应链管理校内硕士",
    "MSAI",
    "no-result-zzz",
  ];
  await page.goto("/");
  const paths = await page.evaluate(
    (qs) =>
      qs.map((q) => {
        const part = window.gradwindowSearchPart(q);
        return [part, window.gradwindowSearchWindows(part)];
      }),
    queries,
  );
  const { records, ...board } = await data("frontend-index");
  const packed = await data("search-board");
  const { prefix, options, deadlineFilters, ...summary } =
    unpackSearchBoard(packed);
  assert.deepEqual(summary, board);
  assert.deepEqual(deadlineFilters, await data("search-deadlines"));
  assert.deepEqual(await data("search-controls"), {
    prefix,
    universityIds: board.universities.map((school) => school.id),
    options,
    deadlineFilters,
  });
  assert.throws(() => unpackSearchBoard({ ...packed, searchVersion: 0 }));
  assert.throws(() =>
    unpackSearchBoard({ ...packed, optionRows: [[-1, {}, []]] }),
  );
  const { universities } = board;
  const closed = await data("frontend-closed");
  const rows = [
    ...decodeRecordBundle(records, universities),
    ...decodeRecordBundle(closed.records, universities),
  ];
  const expectedOptions = new Set(
    rows.map((r) =>
      JSON.stringify({
        universityId: r.universityId,
        intake: r.intake,
        intakeDetails: r.intakeDetails,
        applicantCategories: r.applicantCategories,
        dataStatus: r.dataStatus,
      }),
    ),
  );
  assert.deepEqual(
    options,
    [...expectedOptions].map((item) => JSON.parse(item)),
  );
  const courses = decodeProgrammeSearch(await data("programme-search"));
  const { translations } = await data("programme-translations");
  const size = (payload) => gzipSync(JSON.stringify(payload)).length;
  const common = size(packed);
  assert.ok(common < size({ ...summary, prefix, options }));
  const parts = [];
  for (const [i, [part, path]] of paths.entries()) {
    const query = queries[i];
    const benchmark = query === "MIT" || query === "麻省理工";
    if (routed.includes(query)) assert.ok(path, query);
    if (!path) continue;
    assert.equal(path, part);
    const file = await data(part);
    const payload = file.windows;
    assert.equal(file.part, part);
    assert.ok(part.startsWith(prefix));
    assert.equal(payload.part, part);
    const subset = decodeRecordBundle(payload.records, universities);
    assert.equal(subset.length, payload.count);
    const programmes = decodeProgrammeSearch(file);
    const ids = new Set([
      ...subset.map((r) => r.scopeId),
      ...programmes.map((p) => p.id),
    ]);
    for (const id of ids) {
      const expected = translations[id];
      const label = payload.labels[id];
      assert.equal(label?.zh ?? label, expected?.zh ?? expected, id);
      assert.deepEqual(label?.aliasesZh ?? [], expected?.aliasesZh ?? [], id);
    }
    if (benchmark) {
      const start = query === "MIT" ? "frontend-start" : "frontend-start-zh";
      // Both paths also use the same programme candidates.
      const previous = size(await data(start)) + size(closed);
      assert.ok(common + size(payload) < previous * 0.8, query);
    }
    parts.push({ query, programmes, subset, labels: payload.labels });
  }
  assert.ok(parts.length >= 6);
  for (const zh of [false, true]) {
    const full = matcher(universities, courses, rows, zh ? translations : {});
    // Collect before changing the module's language for any partial matcher.
    const expected = parts.map(({ query }) => full(query));
    for (const [i, { query, programmes, subset, labels }] of parts.entries()) {
      const partial = matcher(
        universities,
        programmes,
        subset,
        zh ? labels : {},
      );
      assert.deepEqual(partial(query), expected[i], query);
    }
  }
  setProgrammeTranslations({});
});
