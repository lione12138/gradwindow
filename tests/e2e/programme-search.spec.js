import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { additionalProgrammes } from "../../web/programme-search.js";
import { programmeSearchText, roundLabel } from "../../web/localization.js";

test("deadline rows link to their own intake and preserve the source", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-12-28T12:00:00Z"));
  await page.goto(
    "/?university=university-of-bristol&status=deadlines&group=deadline&q=Immersive+Arts",
  );
  const row = page.locator(
    '[data-deadline-only="bristol-mumbai-ma-immersive-arts-2027-round-3-deadline"]',
  );
  await expect(row.locator(".program-link")).toHaveAttribute(
    "href",
    "https://application.mumbai.bristol.ac.uk/BristolSignUp",
  );
  await expect(row.locator(".source-link")).toHaveAttribute(
    "href",
    "https://www.mumbai.bristol.ac.uk/programmes/ma-immersive-arts/",
  );
});

test("Yonsei general entry has one complete window and a Korean cutoff", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2027-04-07T12:00:00Z"));
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=yonsei-university&status=open&dates=official&group=deadline&q=Education",
  );
  const row = page.locator(
    '[data-status="open"][data-provenance="official"] .window-card-row',
  );
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("2027年4月6日");
  await expect(row).toContainText("2027年4月13日");
  await expect(row).toContainText("17:00 (UTC+9)");
  await expect(row).toContainText("普通选拔");
  await expect(row.locator(".program-link")).toHaveAttribute(
    "href",
    "https://research.yonsei.ac.kr/edu/graduate/grad_admission.do",
  );
});

test("course headings match catalogue subtitles in order", () => {
  const heading = programmeSearchText("Bioscience: Research & Development MSc");
  expect(heading).toBe(
    programmeSearchText("Bioscience (Research and Development) MSc"),
  );
  expect(heading).not.toContain(
    programmeSearchText("Development and Research"),
  );
  expect(programmeSearchText("M&A and C++")).toBe("m&a and c++");
});

test("earlier windows do not hide intake warnings in catalogue searches", () => {
  const history = [{ universityId: "school", scopeId: "course" }];
  for (const kind of ["intake-unavailable", "conflicting-sources"]) {
    const programme = { id: "course", guidance: { kind } };
    const matches = new Map([["school", [programme]]]);
    expect(
      additionalProgrammes(matches, history, [], true).get("school"),
    ).toEqual([{ programme, deadlines: [], shared: undefined }]);
    expect(additionalProgrammes(matches, history, [], false).size).toBe(0);
  }
});

test("only the reviewed Imperial round carries an open notice", async ({
  page,
}) => {
  const id = "imperial-finance-msc";
  const { policies } = JSON.parse(
    await readFile("data/programme-guidance.json", "utf8"),
  );
  const notice = policies.find((p) => p.programmeIds.includes(id));
  await page.clock.setFixedTime(new Date(notice.verifiedAt + "T12:00:00Z"));
  await page.route("**/data/reviewed-deadlines.json", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.programmeIndex.guidance[id] = notice;
    await route.fulfill({ response, json });
  });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=imperial-college-london&status=deadlines&q=Finance&group=deadline",
  );
  const rows = page.locator(
    '[data-programme-id="imperial-finance-msc"][data-deadline-only]',
  );
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText("第二轮正在接受申请");
  await expect(rows.first()).toContainText("23:59 (UTC+0)");
  await expect(rows.last()).toContainText("23:59 (UTC+1)");
  await expect(rows.filter({ hasText: "正在接受申请" })).toHaveCount(1);
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
});

test("Malaya dental study modes are localised", () => {
  expect(roundLabel("Coursework", "zh")).toBe("授课型");
  expect(roundLabel("Clinical", "zh")).toBe("临床型");
  expect(roundLabel("Clinical", "en")).toBe("Clinical");
});

test("Glasgow rounds and applicant labels are localised", () => {
  expect(roundLabel("International and EU round 3", "zh")).toBe("第 3 轮");
  expect(roundLabel("All applicants round 6", "zh")).toBe("第 6 轮");
  expect(roundLabel("All applicants", "zh")).toBe("所有申请人");
  expect(roundLabel("UK applicants", "zh")).toBe("英国申请人");
  expect(roundLabel("International and EU round 3", "en")).toBe(
    "International and EU round 3",
  );
});

test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-23T12:00:00Z"));
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
});

test("deadline-only records show the verified entry month and eligibility with no reminders", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=massachusetts-institute-of-technology-mit&status=deadlines&group=deadline&q=Evening+MBA",
  );
  const rows = page.locator(
    '[data-programme-id="mit-sloan-evening-mba-program-masters"][data-deadline-only]',
  );
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText("2027 年 8 月");
  await expect(rows.first()).toContainText("2027年2月2日 15:00 (UTC-5)");
  const eligibility = rows.first().locator("a.applicant-category");
  await expect(eligibility).toBeVisible();
  await expect(eligibility).toContainText("不提供学生签证支持");
  await expect(eligibility).toHaveAttribute(
    "href",
    /^https:\/\/mitsloan\.mit\.edu\//,
  );
  await expect(rows.first()).not.toContainText("所有申请人");
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.goto(
    "/?university=the-university-of-hong-kong&status=deadlines&group=deadline&q=Applied+Linguistics",
  );
  const hku = page.locator(
    '[data-programme-id="hku-applied-linguistics-ma"][data-deadline-only]',
  );
  await expect(hku).toHaveCount(2);
  await expect(hku.last()).toContainText("全日制第二轮（补录）");
  await expect(hku.last()).toContainText("2027年2月24日 12:00 (UTC+8)");
});

test("the Stanford round table supplies a complete summer window", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=stanford-university&status=open&dates=official&group=deadline&q=Clinical+Informatics",
  );
  const row = page.locator(
    '[data-status="open"][data-provenance="official"] .window-card-row',
  );
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("2027 夏季 · 第二轮");
  await expect(row).toContainText("2026年11月10日");
  await expect(row).toContainText("2027年1月11日");
  await expect(row.locator(".program-link")).toHaveAttribute(
    "href",
    "https://gradadmissions.stanford.edu/apply/apply-now",
  );
  await expect(row.locator(".calendar-menu")).toHaveCount(1);
});

test("a common opening keeps exclusive local and non-local cutoffs separate", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const school =
    "/?university=the-hong-kong-university-of-science-and-technology&status=open&dates=official&group=deadline&q=Environmental+Science";
  const rows = page.locator(
    '[data-status="open"][data-provenance="official"] .window-card-row',
  );
  for (const [category, label, cutoff, reminder] of [
    ["hkust-local", "香港本地申请人", "2027年6月30日前", "20270629"],
    ["hkust-non-local", "香港非本地申请人", "2027年6月1日前", "20270531"],
  ]) {
    await page.goto(school + "&applicant=" + category);
    await expect(rows).toHaveCount(1);
    await expect(rows).toContainText(label);
    await expect(rows).toContainText("2026年9月1日");
    await expect(rows).toContainText(cutoff);
    const trigger = rows.locator(".calendar-menu-trigger");
    const actions = rows.locator(".calendar-menu-item");
    await expect(actions).toHaveCount(0);
    await trigger.press("Enter");
    await expect(actions).toHaveCount(5);
    const google = new URL(await actions.first().getAttribute("href"));
    expect(google.searchParams.get("dates").split("/")[0]).toBe(reminder);
    await trigger.press("Enter");
    await trigger.click();
    await expect(actions).toHaveCount(5);
    await expect(actions.last()).toBeVisible();
    const download = page.waitForEvent("download");
    await actions.last().click();
    expect((await download).suggestedFilename()).toMatch(/-deadline\.ics$/);
    await expect(trigger).toBeFocused();
    await expect(rows.locator(".calendar-menu")).toHaveCount(1);
    await expect(rows.locator(".program-link")).toHaveAttribute(
      "href",
      "https://fytgs.hkust.edu.hk/apply",
    );
  }
});

test("a reviewed noon deadline expires before the clearing round", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const url =
    "/?university=the-university-of-hong-kong&status=deadlines&group=deadline&q=Building+Services";
  const rows = page.locator(
    '[data-programme-id="hku-engineering-building-services-engineering-msc"][data-deadline-only]',
  );
  await page.clock.setFixedTime(new Date("2027-01-04T03:59:59Z"));
  await page.goto(url);
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("4 Jan 2027 12:00 (UTC+8)");
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
  await page.clock.setFixedTime(new Date("2027-01-04T04:00:00Z"));
  await page.reload();
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Round 2 (Clearing)");
  await expect(rows).toContainText("9 Apr 2027 12:00 (UTC+8)");
});

test("shared international openings retain applicant restrictions and the scholarship exception", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const school =
    "/?university=zhejiang-university&status=open&dates=official&group=deadline";
  const rows = page.locator(
    '[data-status="open"][data-provenance="official"] .window-card-row',
  );
  await page.goto(school + "&applicant=international-polimi-recommended");
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("米兰理工大学推荐");
  await expect(rows).toContainText("不含奖学金");
  await expect(rows).toContainText("2027年5月31日");
  await expect(rows.locator(".program-link")).toHaveAttribute(
    "href",
    "https://intlstudent.zju.edu.cn/",
  );
  await expect(rows.locator(".source-link")).toHaveAttribute("href", /\.pdf$/);
  await page.goto(
    school + "&q=技术转移&applicant=international-china-residence-permit",
  );
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("中国居留许可");
  await expect(rows).toContainText("2027年2月28日");
  await expect(rows).toContainText("2026年11月10日");
  await page.goto(school + "&q=技术转移&applicant=international-students");
  await expect(page.locator("#empty-state")).toBeVisible();
  await expect(rows).toHaveCount(0);
});

test("Oxford's reviewed deadline is searchable directly, without inventing a full window", async ({
  page,
}) => {
  await page.goto("/?q=Social%20Data%20Science");
  const row = page.locator(
    '[data-deadline-only="oxford-social-data-science-msc-full-time-2027-final-deadline"]',
  );
  await expect(row).toBeVisible();
  await expect(row).toContainText("7 Jan 2027");
  await expect(row.locator("td").nth(7).locator("a")).toHaveAttribute(
    "href",
    /ox\.ac\.uk\/admissions\/graduate\/courses\/msc-social-data-science/,
  );
  await expect(row.locator(".calendar-menu")).toHaveCount(0);
  await expect(page.locator("#empty-state")).toBeHidden();
  await page.locator('.status-tab[data-status="all"]').click();
  await expect(row).toBeVisible();
  await page.locator("#hero-search-input").fill("Oxford Social Data Science");
  await expect(row).toBeVisible();
});

test("Australian course policies respect study mode and never add an application window", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.setFixedTime(new Date("2026-12-25T08:00:00Z"));
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const all = (school, term) =>
    "/?university=the-university-of-" +
    school +
    "&status=all&group=deadline&q=" +
    term;
  // Test the catalogue behaviour independently of today's review expiry.
  await page.route("**/data/catalogue/*.json", async (route) => {
    const response = await route.fetch();
    const payload = await response.json();
    for (const [id, kind, textZh] of [
      [
        "sydney-master-of-business-law",
        "general-calendar",
        "第二学期国际生于入学当年 3 月 31 日截止。",
      ],
      [
        "uq-agribusiness-master-5562",
        "relative-year",
        "入学当年第二学期国际生 5 月 31 日、本地生 6 月 30 日。",
      ],
    ]) {
      const row = payload.rows.find((item) => item[0] === id);
      if (!row) continue;
      payload.guidance[id] = {
        kind,
        textZh,
        sourceUrl: payload.urls[row[5]],
        verifiedAt: "2026-12-25",
        reviewThrough: "2027-01-15",
      };
    }
    await route.fulfill({ response, json: payload });
  });
  await page.goto(all("sydney", "Business+Law"));
  const law = page.locator(
    '[data-programme-id="sydney-master-of-business-law"]',
  );
  await expect(law).toHaveAttribute("data-guidance", "general-calendar");
  await expect(law).toContainText("3 月 31 日");
  await expect(law).not.toContainText("5 月 29 日");
  await expect(law.locator(".calendar-menu")).toHaveCount(0);
  await page.goto(all("queensland", "Agribusiness"));
  const uq = page.locator(
    '[data-programme-id="uq-agribusiness-master-5562"][data-guidance="relative-year"]',
  );
  await expect(uq).toContainText("国际生 5 月 31 日、本地生 6 月 30 日");
  await expect(uq.locator(".calendar-menu")).toHaveCount(0);
  await page.goto(
    "/?university=the-university-of-sydney&status=deadlines&group=deadline&q=Leadership+and+Enterprise",
  );
  const mba = page.locator(
    '[data-programme-id="sydney-master-of-business-administration-leadership-and-enterprise"][data-deadline-only]',
  );
  await expect(mba).toHaveCount(4);
  await expect(mba.last()).toContainText("2027 第二学期");
  await expect(mba.last()).toContainText("2027年5月30日");
  await expect(mba.last().locator(".calendar-menu")).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("Melbourne IT separates the two domestic semesters without inventing an opening date", async ({
  page,
}) => {
  const base =
    "/?university=the-university-of-melbourne&group=deadline&status=deadlines&q=Master+of+Information+Technology&applicant=";
  const rows = page.locator(
    '[data-programme-id="melbourne-master-of-information-technology-mc-it"][data-deadline-only]',
  );
  await page.goto(base + "domestic-students");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText("Semester 1 2027");
  await expect(rows.first()).toContainText("12 Feb 2027");
  await expect(rows.last()).toContainText("Semester 2 2027");
  await expect(rows.last()).toContainText("31 May 2027");
  await expect(rows.first().locator("a.applicant-category")).toContainText(
    "CSP",
  );
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
  await page.goto(base + "international-students");
  await expect(page.locator("#empty-state")).toBeVisible();
  await expect(rows).toHaveCount(0);
});

test("a school link can search its catalogue, preserve scope and switch languages", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?university=stanford-university");
  const search = page.locator("#hero-search-input");
  await expect(
    page.locator('[data-group-key="catalogue:stanford-university"]'),
  ).toBeVisible();
  await search.fill("MS Aeronautics and Astronautics");
  const row = page.locator(
    '[data-programme-id="stanford-aeronautics-and-astronautics-ms"]',
  );
  await expect(row).toBeVisible();
  await expect(row.locator(".program-link")).toHaveAttribute(
    "href",
    /stanford\.edu/,
  );
  await expect(row.locator(".calendar-menu")).toHaveCount(0);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    "1",
  );
  await expect(page).toHaveURL(/university=stanford-university&q=MS/);
  await page.reload();
  await expect(row).toBeVisible();
  await search.fill("设计理学硕士");
  const design = page.locator('[data-programme-id="stanford-design-ms"]');
  await expect(design).toBeVisible();
  await page.locator("#language-toggle").click();
  await expect(design).toContainText("设计理学硕士");
  await expect(row).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("a catalogue-only Toronto course shows its source in either board mode", async ({
  page,
}) => {
  for (const query of [
    "?q=Accounting+and+Finance+%28MAccFin%29",
    "?status=all&group=deadline&q=Accounting+and+Finance+%28MAccFin%29",
  ]) {
    await page.goto("/" + query);
    const row = page.locator(
      '[data-programme-id="toronto-accounting-and-finance-maccfin"]',
    );
    await expect(row).toBeVisible();
    await expect(row.locator(".program-link")).toHaveAttribute(
      "href",
      /utoronto\.ca/,
    );
    await expect(row.locator("td").nth(5)).toHaveText("—");
    await expect(row.locator(".calendar-menu")).toHaveCount(0);
  }
});

test("a named CMU programme finds its explicit school group without duplicating dates", async ({
  page,
}) => {
  await page.goto(
    "/?university=carnegie-mellon-university&q=MS+in+Computer+Science",
  );
  const course = page.locator('[data-programme-id="cmu-computer-science-ms"]');
  await expect(course).toBeVisible();
  await expect(course).toHaveAttribute(
    "data-shared-scope",
    "cmu-scs-graduate-programmes",
  );
  await expect(course).toContainText("Shared window");
  await expect(course.locator(".calendar-menu")).toHaveCount(0);
  await expect(
    page.locator("[data-provenance] .window-card-row").first(),
  ).toContainText("Computer Science");
});

test("Chinese search surfaces scoped rolling policies and time-limited open notices", async ({
  page,
}) => {
  // The builder removes expired guidance. Replay these reviewed policies
  // against the fixed clock even after the production review period ends.
  const { policies } = JSON.parse(
    await readFile("data/programme-guidance.json", "utf8"),
  );
  const notice = policies.find((x) =>
    x.programmeIds.includes("oxford-social-data-science-msc-full-time"),
  );
  await page.clock.setFixedTime(new Date(notice.verifiedAt + "T12:00:00Z"));
  await page.route(
    /\/data\/(programme-search|search\/[a-f0-9]+-\d+)\.json$/,
    async (route) => {
      const response = await route.fetch();
      const payload = await response.json();
      for (const policy of policies) {
        for (const id of policy.programmeIds) {
          if (policy === notice || policy.kind === "rolling-year-round")
            payload.guidance[id] ??= policy;
        }
      }
      await route.fulfill({ response, json: payload });
    },
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto("/?q=" + encodeURIComponent("社会数据科学"));
  const oxford = page.locator(
    '[data-programme-id="oxford-social-data-science-msc-full-time"]',
  );
  await expect(oxford).toContainText("社会数据科学");
  await expect(oxford).toHaveAttribute("data-guidance", "open-confirmed");
  await expect(oxford.locator("td").nth(4)).toContainText("已开放");
  await expect(oxford.locator("td").nth(4)).toContainText(notice.verifiedAt);
  await expect(oxford.locator(".calendar-menu")).toHaveCount(0);
  const expired = new Date(notice.reviewThrough + "T12:00:00Z");
  expired.setUTCDate(expired.getUTCDate() + 1);
  await page.clock.setFixedTime(expired);
  await page.reload();
  await expect(oxford).toContainText("精确开放日期尚未核实");
  await expect(oxford).not.toContainText("已开放");
  await page.locator("#hero-search-input").fill("在职计算机科学");
  const jhu = page.locator(
    '[data-programme-id="jhu-engineering-professionals-computer-science-ms"]',
  );
  await expect(jhu).toHaveAttribute("data-guidance", "rolling-year-round");
  await expect(jhu).toContainText("全年滚动");
  await expect(jhu.locator("td").nth(7).locator("a").first()).toHaveAttribute(
    "href",
    /^https:\/\/ep\.jhu\.edu\/admissions-aid\//,
  );
  await expect(jhu.locator("td").nth(7).locator("a").first()).toBeVisible();
  await expect(
    jhu.locator("td").nth(7).locator(".date-secondary"),
  ).toBeVisible();
  await expect(jhu.locator(".calendar-menu")).toHaveCount(0);
});

test("confirmed staged windows replace their former deadline-only rows", async ({
  page,
}) => {
  await page.goto(
    "/?university=the-university-of-manchester&q=MSc+Advanced+Computer+Science&dates=official&group=deadline",
  );
  const rows = page.locator(
    '[data-provenance="official"][data-status="open"] .window-card-row',
  );
  await expect(rows).toHaveCount(3);
  for (const [i, date] of [
    "1 Jan 2027",
    "26 Feb 2027",
    "21 May 2027",
  ].entries()) {
    await expect(rows.nth(i)).toContainText("Stage " + (i + 2));
    await expect(rows.nth(i)).toContainText("10 Oct 2026");
    await expect(rows.nth(i)).toContainText(date);
    await expect(rows.nth(i).locator(".calendar-menu")).toHaveCount(1);
  }
  await page.goto(
    "/?status=deadlines&group=deadline&university=the-university-of-manchester&q=MSc+Advanced+Computer+Science",
  );
  await expect(page.locator("#empty-state")).toBeVisible();
  await expect(page.locator("[data-deadline-only]")).toHaveCount(0);
});

test("conflicting architecture dates show both sources without a bookable deadline", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const { policies } = JSON.parse(
    await readFile("data/programme-guidance.json", "utf8"),
  );
  const conflict = policies.find((x) =>
    x.programmeIds.includes("gatech-architecture-march-atlanta-master"),
  );
  await page.clock.setFixedTime(new Date(conflict.verifiedAt + "T12:00:00Z"));
  await page.route(
    "**/data/catalogue/georgia-institute-of-technology.json",
    async (route) => {
      const response = await route.fetch();
      const payload = await response.json();
      for (const p of policies.filter((x) => x.kind === "conflicting-sources"))
        payload.guidance[p.programmeIds[0]] ??= p;
      await route.fulfill({ response, json: payload });
    },
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(
    "/?university=georgia-institute-of-technology&q=Architecture",
  );
  const row = page.locator(
    '[data-programme-id="gatech-architecture-march-atlanta-master"]',
  );
  await expect(row).toHaveAttribute("data-guidance", "conflicting-sources");
  await expect(row).toContainText("截止日有冲突");
  await expect(
    row.locator('td:nth-child(8) a[href^="https://arch.gatech.edu/"]'),
  ).toBeVisible();
  await expect(
    row.locator('td:nth-child(8) a[href^="https://gradapp.gatech.edu/"]'),
  ).toBeVisible();
  await expect(row.locator(".calendar-menu")).toHaveCount(0);
  await expect(row).not.toHaveAttribute("data-closes-at", /.+/);
});

test("Berkeley MPA final round keeps the visa restriction in its result", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const base =
    "/?university=university-of-california-berkeley-ucb&q=Public+Affairs&dates=official&group=deadline&applicant=";
  const rows = page.locator(
    '[data-provenance="official"][data-status="open"] .window-card-row',
  );
  await page.goto(base + "no-f1-j1-visa-required");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("无需 F-1 或 J-1 签证");
  await expect(rows.first()).toContainText("2027年3月1日");
  await expect(rows.first().locator(".calendar-menu")).toHaveCount(1);
  await page.goto(base + "all");
  await expect(rows.first()).toContainText("2027年2月1日");
});

test("Scheller submission rounds exclude portal placeholder dates", async ({
  page,
}) => {
  await page.goto(
    "/?university=georgia-institute-of-technology&q=Evening+MBA&status=deadlines&group=deadline&applicant=no-f1-j1-sponsorship-required",
  );
  const rows = page.locator(
    '[data-programme-id="gatech-business-administration-evening-mba-mba-evening-master"]',
  );
  await expect(rows).toHaveCount(4);
  for (const [i, date] of [
    "2027-01-30",
    "2027-03-05",
    "2027-04-30",
    "2027-06-15",
  ].entries()) {
    await expect(rows.nth(i)).toHaveAttribute("data-closes-at", date);
    await expect(rows.nth(i)).toContainText("Round " + (i + 1));
    await expect(rows.nth(i)).toContainText(
      "not requiring F-1 or J-1 sponsorship",
    );
  }
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
});

test("Georgia Tech uses the on-campus rounds for management", async ({
  page,
}) => {
  await page.goto(
    "/?university=georgia-institute-of-technology&q=Major+in+Management&dates=official&group=deadline",
  );
  const rows = page.locator(
    '[data-provenance="official"][data-status="open"] .window-card-row',
  );
  await expect(rows).toHaveCount(3);
  for (const [i, date] of [
    "8 Jan 2027",
    "10 Mar 2027",
    "14 May 2027",
  ].entries()) {
    await expect(rows.nth(i)).toContainText("Round " + (i + 2));
    await expect(rows.nth(i)).toContainText("17 Aug 2026");
    await expect(rows.nth(i)).toContainText(date);
    await expect(rows.nth(i).locator(".calendar-menu")).toHaveCount(1);
  }
});

test("Southampton separates international ATAS deadlines and UK applicants", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const url =
    "/?status=deadlines&group=deadline&university=university-of-southampton&q=Aerodynamics&applicant=";
  const row = page.locator(
    '[data-programme-id="southampton-aerodynamics-and-computation-msc"]',
  );
  for (const [category, date, label] of [
    ["international-atas-required", "2027-07-28", "需 ATAS 审查"],
    ["international-atas-exempt", "2027-08-18", "免 ATAS 审查"],
    ["domestic-students", "2027-09-01", "本地/国内申请人"],
  ]) {
    await page.goto(url + category);
    await expect(row).toHaveCount(1);
    await expect(row).toHaveAttribute("data-closes-at", date);
    await expect(row).toContainText(label);
    await expect(row).toContainText("2027 年 9 月");
    await expect(row.locator(".calendar-menu")).toHaveCount(0);
  }
});

test("Birmingham separates visa routes and keeps unverified openings out of calendars", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  const url =
    "/?status=deadlines&group=deadline&university=university-of-birmingham&q=Clinical+Exercise+Physiology&applicant=";
  const result = page.locator(
    '[data-programme-id="birmingham-msc-clinical-exercise-physiology"]',
  );
  for (const [category, date, label] of [
    ["requires-uk-study-visa", "2027-07-02", "需要英国学生签证"],
    ["does-not-require-uk-study-visa", "2027-08-27", "无需英国学生签证"],
  ]) {
    await page.goto(url + category);
    await expect(result).toHaveCount(1);
    await expect(result).toHaveAttribute("data-closes-at", date);
    await expect(result).toContainText(label);
    await expect(result.locator(".calendar-menu")).toHaveCount(0);
    await page.goto(
      "/?status=open&dates=official&group=deadline&university=university-of-birmingham&q=International+Business&applicant=" +
        category,
    );
    const current = page
      .locator(
        '[data-status="open"][data-provenance="official"] .window-card-row',
      )
      .first();
    await expect(current).toContainText(label);
    await expect(current).toContainText("2026年10月1日");
    await expect(current).toContainText(
      date === "2027-07-02" ? "2027年7月2日" : "2027年8月27日",
    );
    await expect(current.locator(".calendar-menu-trigger")).toBeVisible();
  }
});

test("Southampton limits clinical deadlines to UK practitioners", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?university=university-of-southampton&status=deadlines&group=deadline&q=Advanced+Clinical+Practice",
  );
  const rows = page.locator(
    'tr[data-deadline-only][data-programme-id^="southampton-advanced-clinical-practice-"]',
  );
  await expect(rows).toHaveCount(3);
  for (const row of await rows.all()) {
    await expect(row).toHaveAttribute("data-closes-at", "2027-07-28");
    await expect(row).toContainText("仅限符合条件的英国本地在职医护人员");
  }
  await expect(rows.locator(".calendar-menu")).toHaveCount(0);
});

test("reviewed dates can be browsed by school and deadline without fetching the full catalogue", async ({
  page,
}) => {
  const files = [];
  page.on("request", (r) => files.push(r.url().split("/").pop()));
  await page.goto("/");
  const tab = page.locator('.status-tab[data-status="deadlines"]');
  await expect(page.locator("#count-deadlines")).toHaveText(/^[1-9]\d*$/);
  const count = await page.locator("#count-deadlines").innerText();
  const all = await page.locator("#count-all").innerText();
  await tab.click();
  await expect(tab).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#count-all")).toHaveText(all);
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    count,
  );
  const group = page.locator(
    '[data-group-key="catalogue:university-of-edinburgh"]',
  );
  const next = page.locator("#application-groups .pagination-button").last();
  // The reviewed list grows as new schools publish earlier deadlines.
  while (!(await group.count()) && (await next.isEnabled())) {
    await next.click();
  }
  await expect(group).toContainText("7 Jan 2027");
  await group.locator(".university-group-toggle").click();
  await expect(
    page
      .locator(
        '[data-programme-id="edinburgh-counselling-interpersonal-dialogue-mcouns"]',
      )
      .first(),
  ).toBeVisible();
  await page.locator('[data-board-mode="deadline"]').click();
  const rows = page.locator("[data-deadline-only]");
  await expect(rows.first()).toBeVisible();
  const dates = await rows.evaluateAll((nodes) =>
    nodes.map((node) => node.dataset.closesAt),
  );
  expect(dates).toEqual([...dates].sort());
  expect(dates.every((d) => d >= "2026-12-23")).toBeTruthy();
  await expect(page.locator("#application-groups .calendar-menu")).toHaveCount(
    0,
  );
  await expect(
    page.locator("#application-groups [data-provenance]"),
  ).toHaveCount(0);
  await expect(page).toHaveURL(/status=deadlines&group=deadline/);
  await page.reload();
  await expect(rows.first()).toBeVisible();
  expect(files).not.toContain("programme-index.json");
  expect(files).not.toContain("programme-search.json");
  expect(files).not.toContain("frontend-closed.json");
  await page.locator('.status-tab[data-status="open"]').click();
  await expect(rows).toHaveCount(0);
  await expect(page.locator("[data-provenance]").first()).toBeVisible();
});

test("deadline-only search respects intake, applicant category, expiry and language", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto(
    "/?q=MSc+Social+Work&university=university-of-bristol&status=deadlines&group=deadline&intake=fall%3A2027&applicant=international-students",
  );
  const row = page.locator('[data-programme-id="bristol-msc-social-work"]');
  await expect(row).toHaveCount(1);
  await expect(row).toHaveAttribute("data-closes-at", "2027-06-18");
  await expect(row).toContainText("提前截止");
  await expect(page.locator("#intake-filter")).toHaveValue("fall:2027");
  await expect(page.locator("#mobile-status")).toHaveValue("deadlines");
  await page.goto(
    "/?q=MSc+Social+Work&university=university-of-bristol&status=deadlines&group=deadline&applicant=domestic-students",
  );
  await expect(row).toHaveCount(1);
  await expect(row).toHaveAttribute("data-closes-at", "2027-08-05");
  await expect(row).toContainText("提前截止");
  await page.clock.setFixedTime(new Date("2027-06-19T12:00:00Z"));
  await page.goto(
    "/?q=MSc+Social+Work&university=university-of-bristol&status=deadlines&group=deadline&applicant=international-students",
  );
  await expect(page.locator("#empty-state")).toBeVisible();
  await expect(row).toHaveCount(0);
  await page.goto(
    "/?q=MSc+Social+Work&university=university-of-bristol&status=deadlines&group=deadline",
  );
  await expect(row).toHaveCount(1);
  await expect(row).toHaveAttribute("data-closes-at", "2027-08-05");
  await page.clock.setFixedTime(new Date("2027-08-06T12:00:00Z"));
  await page.reload();
  await expect(page.locator("#empty-state")).toBeVisible();
  await expect(row).toHaveCount(0);
});

test("fall intake includes reviewed dates without treating an academic year as a fall intake", async ({
  page,
}) => {
  await page.goto("/?q=Social+Data+Science&intake=fall%3A2027");
  await expect(
    page.locator(
      '[data-programme-id="oxford-social-data-science-msc-full-time"]',
    ),
  ).toBeVisible();
  await page.goto(
    "/?status=deadlines&group=deadline&university=yale-university&intake=fall%3A2027",
  );
  await expect(
    page.locator('[data-programme-id="yale-computer-science-ms"]'),
  ).toBeVisible();
  await page.goto(
    "/?status=deadlines&group=deadline&university=harvard-university&intake=fall%3A2027",
  );
  await expect(
    page.locator('[data-programme-id="harvard-biomedical-informatics-mmsc"]'),
  ).toBeVisible();
  await expect(
    page.locator('[data-programme-id="harvard-middle-eastern-studies-am"]'),
  ).toHaveCount(0);
  await page.locator("#intake-filter").selectOption("academic:2027");
  await expect(
    page.locator('[data-programme-id="harvard-middle-eastern-studies-am"]'),
  ).toBeVisible();
});
