import { test } from "@playwright/test";
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import { homeDetailGroups } from "../../scripts/home-board.mjs";
import { compact } from "../../scripts/search-windows.mjs";
import {
  decodeRecordBundle,
  unpackHomeBoard,
  unpackTrackerIndex,
} from "../../web/frontend-data.js";
import { schoolDateRange } from "../../web/window-grouping.js";
import { groupRecordsByProvenance } from "../../web/window-provenance.js";

test("school summaries keep source order and the first deadline tie", () => {
  const earliest = { opensAt: "2026-06-10", closesAt: "2026-11-15" };
  const predicted = { ...earliest, dataStatus: "predicted" };
  const recurring = { ...earliest, dataStatus: "recurring" };
  const late = { opensAt: "2026-05-15", closesAt: "2027-02-01" };
  const review = { ...predicted, trustStatus: "stale" };
  const rows = [predicted, late, review, recurring, earliest, { ...late }];
  assert.deepEqual(groupRecordsByProvenance(rows), [
    { kind: "official", records: [late, earliest, rows[5]] },
    { kind: "recurring", records: [recurring] },
    { kind: "predicted", records: [predicted] },
    { kind: "review", records: [review] },
  ]);
  assert.equal(schoolDateRange(rows).earliestOpen, "2026-05-15");
  assert.equal(schoolDateRange(rows).nearestDeadline, predicted);
  assert.equal(schoolDateRange(rows, true).nearestDeadline, late);
  assert.equal(rows[0], predicted);
});

async function data(name) {
  return JSON.parse(await readFile("site/data/" + name + ".json", "utf8"));
}

async function startup() {
  const { version } = await data("home-version");
  const packed = await data("frontend-start-home-" + version);
  const html = await readFile("site/index.html", "utf8");
  const day = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  return { packed, version, day, home: unpackHomeBoard(packed, version, day) };
}

test("the home summary and every school restore the full public board in order", async () => {
  const { packed, version, home } = await startup();
  const size = (value) => gzipSync(JSON.stringify(value)).length;
  const bytes = size(packed);
  const english = size(await data("frontend-start"));
  assert.ok(bytes * 2 < english, "home " + bytes + " vs English " + english);

  const original = await data("frontend-index");
  const expected = decodeRecordBundle(original.records, original.universities);
  const { labels, controls } = unpackTrackerIndex(
    await data("frontend-start-zh"),
  );
  const labelsFor = (rows) =>
    Object.fromEntries(
      rows
        .filter((row) => labels[row.scopeId])
        .map((row) => [row.scopeId, labels[row.scopeId]]),
    );
  assert.deepEqual(home.controls, controls);
  for (const key of [
    "meta",
    "universities",
    "rankings",
    "applicantCategoryLabels",
  ])
    assert.deepEqual(home.board[key], original[key], key);
  const visible = packed.visible.positions;
  assert.deepEqual(
    home.board.rows,
    visible.map((i) => expected[i]),
  );
  assert.deepEqual(home.labels, labelsFor(home.board.rows));

  const fields = [
    "universityId",
    "school",
    "schoolZh",
    "qsRank",
    "country",
    "region",
    "intake",
    "intakeDetails",
    "applicantCategories",
    "opensAt",
    "closesAt",
    "dataStatus",
    "deadlineSemantics",
    "trustStatus",
    "cutoffTime",
    "applicationUrl",
  ];
  const scopes = new Map();
  const detailed = new Set(visible);
  assert.equal(detailed.size, visible.length);
  const entries = expected.map((record, i) => ({
    record,
    row: original.records.rows[i],
    bundle: original.records,
    i,
  }));
  const { visible: mandatory, candidates } = homeDetailGroups(
    entries,
    packed.snapshotDate,
    original.universities,
  );
  const baseline = [...mandatory];
  const before = size({
    ...packed,
    visible: {
      version,
      positions: baseline.map((e) => e.i),
      records: compact(baseline),
      labels: labelsFor(baseline.map((e) => e.record)),
    },
  });
  assert.ok(bytes - before <= 4_000, "expansion bytes " + (bytes - before));
  const included = new Set(baseline.map((e) => e.i));
  for (const group of candidates) {
    const extra = [...group.entries].filter((e) => !mandatory.has(e));
    if (extra.some((e) => detailed.has(e.i))) {
      for (const e of extra) included.add(e.i);
    }
  }
  assert.deepEqual(detailed, included, "only complete, eligible groups");
  assert.equal(home.rows.length, expected.length);
  for (const [i, row] of expected.entries()) {
    const summary = home.rows[i];
    if (!scopes.has(row.scopeId)) scopes.set(row.scopeId, scopes.size);
    assert.equal(summary.homeScope, scopes.get(row.scopeId), row.id);
    for (const key of fields)
      assert.deepEqual(summary[key], row[key], row.id + " " + key);
    if (detailed.has(i)) {
      assert.deepEqual(summary, { ...row, homeScope: scopes.get(row.scopeId) });
    } else {
      for (const key of ["id", "scopeId", "sourceUrl"])
        assert.ok(!Object.hasOwn(summary, key), row.id + " " + key);
    }
  }

  const restored = Array(expected.length);
  for (const [school, { index, slots }] of home.positions) {
    assert.equal(original.universities[index].id, school);
    const file = await data("home/" + version + "-" + index);
    assert.deepEqual(file.positions, slots, school);
    const details = home.decode(file, school);
    assert.deepEqual(file.labels, labelsFor(details), school);
    for (const [n, i] of file.positions.entries()) {
      assert.equal(restored[i], undefined, "duplicate position " + i);
      restored[i] = details[n];
    }
  }
  for (const [i, row] of expected.entries())
    assert.deepEqual(restored[i], row, "position " + i + " " + row.id);
});

test("small expansion groups retain timed rounds across all preview days", () => {
  const schools = [{ qsPosition: 2 }, { qsPosition: 1 }, { qsPosition: 21 }];
  const entry = (index, opensAt, cutoffTime) => ({
    row: [null, index],
    record: {
      universityId: String(index),
      opensAt,
      closesAt: "2030-01-02",
      cutoffTime,
      trustStatus: "current",
      dataStatus: "official",
    },
  });
  const timed = entry(1, "2030-01-01", "23:59:00-05:00");
  const next = entry(1, "2030-01-02");
  const always = entry(1, "2030-01-01");
  const other = [0, 0, 2, 2].map((i) => entry(i, "2030-01-01"));
  const { visible, candidates } = homeDetailGroups(
    [...other, timed, next, always],
    "2030-01-01",
    schools,
  );
  assert.deepEqual(
    candidates.map((g) => g.rank),
    [1, 2],
  );
  assert.deepEqual(candidates[0].entries, new Set([timed, next, always]));
  assert.ok(visible.has(timed));
});

test("the home board rejects mismatched snapshots, schools and details", async () => {
  const { packed, version, day, home } = await startup();
  assert.throws(() => unpackHomeBoard(packed, "stale", day));
  assert.throws(() => unpackHomeBoard(packed, version, "2000-01-01"));
  const [school, other] = home.positions.keys();
  const file = await data(
    "home/" + version + "-" + home.positions.get(school).index,
  );
  assert.throws(() => home.decode(file, other));
  assert.throws(() => home.decode({ ...file, version: "stale" }, school));
  const truncated = { ...file, positions: file.positions.slice(1) };
  assert.throws(() => home.decode(truncated, school));
  file.records.rows[0][1] = home.positions.get(other).index;
  assert.throws(() => home.decode(file, school));
});
