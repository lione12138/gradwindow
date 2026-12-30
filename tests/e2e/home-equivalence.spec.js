import { test } from "@playwright/test";
import { strict as assert } from "node:assert";
import { readFile } from "node:fs/promises";
import { gzipSync } from "node:zlib";
import {
  decodeRecordBundle,
  unpackHomeBoard,
  unpackTrackerIndex,
} from "../../web/frontend-data.js";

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
