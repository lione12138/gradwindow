import { expect, test } from "@playwright/test";

test.use({ timezoneId: "Asia/Shanghai" });

async function groups(page, rows) {
  await page.goto("/");
  return page.evaluate(async (entries) => {
    const { focusGroups } = await import("/account-focus.js");
    const keys = ["university:school"];
    const records = new Map();
    const stages = new Map();
    const checklists = new Map();
    for (const { id, saved = true, stage, checklist, ...fields } of entries) {
      const key = "window:" + id;
      records.set(id, {
        id,
        universityId: "school",
        dataStatus: "official",
        trustStatus: "current",
        opensAt: "2030-10-01",
        closesAt: "2030-12-25",
        ...fields,
      });
      if (saved) keys.push(key);
      if (stage) stages.set(key, stage);
      if (checklist) checklists.set(key, checklist);
    }
    const { due, materials, waiting } = focusGroups({
      keys,
      records,
      stages,
      checklists,
      now: new Date("2030-12-25T09:00:00+08:00"),
    });
    return {
      due: due.map(({ key, days }) => [key, days]),
      materials: materials.map(({ key }) => key),
      waiting: waiting.map(({ key }) => key),
    };
  }, rows);
}

test("deadline priorities cover open official rounds through day seven, including exclusive deadlines", async ({
  page,
}) => {
  const { due } = await groups(page, [
    { id: "last", closesAt: "2031-01-02", deadlineSemantics: "before" },
    { id: "outside", closesAt: "2031-01-02" },
    { id: "today" },
    { id: "expired", deadlineSemantics: "before" },
    { id: "later", opensAt: "2030-12-26", closesAt: "2030-12-28" },
    { id: "estimate", dataStatus: "predicted" },
    { id: "policy", dataStatus: "recurring" },
    { id: "review", trustStatus: "stale" },
    { id: "school-only", saved: false },
  ]);
  expect(due).toEqual([
    ["window:today", 0],
    ["window:last", 7],
  ]);
});

test("timed deadlines use actual instants for expiry and ordering and local dates for days remaining", async ({
  page,
}) => {
  const { due } = await groups(page, [
    { id: "tomorrow", cutoffTime: "17:00-05:00" },
    { id: "us", closesAt: "2030-12-24", cutoffTime: "23:30-05:00" },
    { id: "at-cutoff", cutoffTime: "09:00+08:00" },
    { id: "local", cutoffTime: "10:00+08:00" },
    { id: "past", cutoffTime: "08:59+08:00" },
  ]);
  expect(due).toEqual([
    ["window:local", 0],
    ["window:us", 0],
    ["window:tomorrow", 1],
  ]);
});

test("one round can need both actions while only explicit waiting labels survive the deadline", async ({
  page,
}) => {
  const checklist = { ready: 2, total: 5 };
  const expired = "2030-12-24";
  const later = "2031-02-01";
  expect(
    await groups(page, [
      { id: "both", stage: "preparing", checklist },
      { id: "submitted", stage: "submitted", checklist },
      { id: "admitted", stage: "admitted", checklist },
      { id: "decision", stage: "waiting", closesAt: expired, checklist },
      { id: "expired", closesAt: expired, checklist },
      { id: "untouched", closesAt: later },
      { id: "complete", closesAt: later, checklist: { ready: 3, total: 3 } },
      { id: "skipped", closesAt: later, checklist: { ready: 0, total: 0 } },
      { id: "removed", saved: false, checklist },
      { id: "hidden", saved: false, stage: "waiting" },
    ]),
  ).toEqual({
    due: [["window:both", 0]],
    materials: ["window:both"],
    waiting: ["window:decision"],
  });
});
