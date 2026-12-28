import { expect, test } from "@playwright/test";
import { decodeRecordBundle } from "../../web/frontend-data.js";
import { groupEquivalentWindows } from "../../web/window-grouping.js";

const school = "mcgill-university";
const programme = "mcgill-genetic-counselling-msc-non-thesis";
const prerequisite = {
  shortText: "Register for the NMS Match first.",
  shortTextZh: "须先注册 NMS 配对。",
  text: "If you have not registered for the NMS Match, check with the program before applying.",
  textZh: "尚未注册 NMS 配对的申请人，请先向项目方确认能否补办。",
  sourceUrl:
    "https://www.mcgill.ca/humangenetics/our-programs/msc-genetic-counselling/admission-process",
};

// Fixed v4 fixtures keep the tests independent of the live intake and review dates.
function bundle(schoolIndex) {
  const dictionaries = {
    predictionIds: [["", "-international"]],
    scopes: [
      [programme, "programme", "Genetic Counselling (M.Sc.)"],
      [
        "mcgill-civil-engineering-msc",
        "programme",
        "Civil Engineering (M.Sc.)",
      ],
    ],
    intakes: [["Fall 2027", { cycleYear: 2027, term: "fall", startMonth: 9 }]],
    rounds: ["1st round (Part-time)"],
    categorySets: [["international-students"]],
    statuses: ["official", "predicted", "recurring"],
    urls: [
      "https://www.mcgill.ca/gradapplicants/apply",
      "https://www.mcgill.ca/gradapplicants/program/genetic-counselling-msc-non-thesis",
      "https://www.mcgill.ca/gradapplicants/program/civil-engineering-msc",
    ],
  };
  const rows = [0, 1].map((scope) => [
    scope ? "civil" : 0,
    schoolIndex,
    scope,
    0,
    0,
    0,
    "2026-09-15",
    "2027-01-01",
    0,
    scope + 1,
    "2026-12-25",
    null,
    0,
    -1,
    -1,
    null,
    -1,
    -1,
    -1,
  ]);
  return {
    version: 4,
    dictionaries,
    rows,
    prerequisites: { [programme + "-international"]: prerequisite },
  };
}

test("prerequisites only apply to matching official IDs and different cutoff times stay separate", () => {
  const data = bundle(0);
  const schools = [{ id: school }];
  for (const status of [1, 2]) {
    const row = [...data.rows[0]];
    row[0] = "other-" + status;
    row[12] = status;
    data.prerequisites[row[0]] = prerequisite;
    data.rows.push(row);
  }
  const [official, plain, prediction, recurring] = decodeRecordBundle(
    data,
    schools,
  );
  expect(official.prerequisite).toEqual(prerequisite);
  for (const row of [plain, prediction, recurring])
    expect(row.prerequisite).toBeUndefined();
  delete data.prerequisites;
  expect(decodeRecordBundle(data, schools)[0].prerequisite).toBeUndefined();

  const timed = ["12:00+08:00", "17:00+08:00", "12:00+08:00"];
  data.rows = timed.map((cutoff, i) => {
    const row = [...data.rows[1]];
    row[0] = "timed-" + i;
    row[19] = cutoff;
    return row;
  });
  const decoded = decodeRecordBundle(data, schools);
  expect(decoded.map((record) => record.cutoffTime)).toEqual(timed);
  expect(
    groupEquivalentWindows([plain, ...decoded]).map((group) =>
      group.records.map((row) => row.id),
    ),
  ).toEqual([["civil"], ["timed-0", "timed-2"], ["timed-1"]]);
});

test("shared conditions bind to the official row and its own source", () => {
  const data = bundle(0);
  delete data.prerequisites;
  data.dictionaries.urls = ["https://a.test", "https://b.test"];
  data.dictionaries.sourceConditions = [{ text: "Once per year" }];
  data.rows = [0, 0, 1, 2].map((status, index) => {
    const row = [...data.rows[1]];
    row[9] = index % 2;
    row[12] = status;
    row[19] = index ? null : "12:00+08:00";
    row[20] = 0;
    return row;
  });
  const [first, second, estimate, recurring] = decodeRecordBundle(data, []);
  expect(first.prerequisite.sourceUrl).toBe("https://a.test");
  expect(first.cutoffTime).toBe("12:00+08:00");
  expect(second.prerequisite.sourceUrl).toBe("https://b.test");
  expect(second.cutoffTime).toBeUndefined();
  expect(estimate.prerequisite).toBeUndefined();
  expect(recurring.prerequisite).toBeUndefined();
});

for (const language of ["en", "zh"]) {
  test(
    "official prerequisite stays on its own programme and links to the department in " +
      language,
    async ({ page }) => {
      const chinese = language === "zh";
      if (chinese) await page.setViewportSize({ width: 390, height: 844 });
      await page.clock.setFixedTime(new Date("2026-12-25T12:00:00Z"));
      await page.addInitScript(
        (lang) => localStorage.setItem("gradwindow:language", lang),
        language,
      );
      await page.route("https://static.cloudflareinsights.com/**", (route) =>
        route.abort(),
      );
      await page.route("**/data/frontend-start*.json", (route) =>
        route.abort(),
      );
      await page.route("**/data/frontend-index.json", async (route) => {
        const response = await route.fetch();
        const payload = await response.json();
        payload.records = bundle(
          payload.universities.findIndex((u) => u.id === school),
        );
        await route.fulfill({ response, json: payload });
      });
      await page.route("**/data/university/mcgill-university.json", (route) =>
        route.fulfill({ json: { records: [] } }),
      );
      await page.goto("/?university=" + school + "&group=deadline");
      const section = page.locator(
        '[data-status="open"][data-provenance="official"]',
      );
      const rows = section.locator(".window-card-row");
      await expect(rows).toHaveCount(2);
      await expect(rows.first()).toContainText(
        chinese ? "第 1 轮（非全日制）" : "1st round (Part-time)",
      );
      const note = section.locator(".window-prerequisite");
      await expect(note).toBeVisible();
      await expect(note).toHaveText(
        chinese ? prerequisite.shortTextZh : prerequisite.shortText,
      );
      const affected = rows.filter({
        has: page.locator(".window-prerequisite"),
      });
      await expect(affected.locator(".program-link")).toHaveAttribute(
        "href",
        /gradapplicants\/apply$/,
      );
      await expect(
        affected.locator(".application-source-cell .source-link"),
      ).toHaveAttribute("href", /genetic-counselling-msc-non-thesis$/);
      await expect(affected.locator(".calendar-menu")).toHaveCount(1);
      await note.click();
      const panel = page.locator("#window-detail-panel");
      await expect(
        panel.locator(".window-detail-deadline .window-prerequisite"),
      ).toHaveText(chinese ? prerequisite.textZh : prerequisite.text);
      await expect(panel.locator(".window-detail-deadline a")).toHaveAttribute(
        "href",
        prerequisite.sourceUrl,
      );
      await expect(panel.locator(".window-detail-source a")).toHaveAttribute(
        "href",
        /genetic-counselling-msc-non-thesis$/,
      );
      await page.keyboard.press("Escape");
      await expect(panel).toBeHidden();
      await rows
        .filter({ hasNot: page.locator(".window-prerequisite") })
        .press("Enter");
      await expect(panel).toBeVisible();
      await expect(panel.locator(".window-prerequisite")).toHaveCount(0);
    },
  );
}

test("an open board moves only the timed row at the cutoff without a reload", async ({
  page,
}) => {
  await page.clock.install({ time: new Date("2027-01-01T03:58:00Z") });
  await page.clock.pauseAt(new Date("2027-01-01T03:59:59Z"));
  await page.route("**/data/frontend-start*.json", (route) => route.abort());
  await page.route("**/data/frontend-index.json", async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    payload.records = bundle(
      payload.universities.findIndex((u) => u.id === school),
    );
    payload.records.rows[0][19] = "12:00+08:00";
    await route.fulfill({ response, json: payload });
  });
  await page.goto("/?university=" + school + "&group=deadline");
  const open = page.locator(
    '[data-status="open"][data-provenance="official"] .window-card-row',
  );
  await expect(open).toHaveCount(2);
  await page.clock.fastForward(1000);
  await expect(open).toHaveCount(1);
  await expect(open.locator(".window-prerequisite")).toHaveCount(0);
});

test("all-day reminders retain the study mode, exact time and prerequisite", async ({
  page,
}) => {
  await page.goto("/");
  const body = await page.evaluate(async (note) => {
    const { icsFileBody } = await import("/calendar-export.js");
    return icsFileBody({
      id: "reviewed",
      school: "Example",
      program: "MSc",
      round: "First round (Full-time)",
      closesAt: "2027-01-01",
      cutoffTime: "11:59+08:00",
      dataStatus: "official",
      prerequisite: note,
    });
  }, prerequisite);
  expect(body).toContain("First round (Full-time)");
  expect(body).toContain("2027-01-01T11:59+08:00");
  expect(body).toContain(prerequisite.sourceUrl);
  expect(body).toContain("DTSTART;VALUE=DATE:20270101");
});
