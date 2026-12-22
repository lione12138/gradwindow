import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test("Polimi programme links and remaining-place rounds stay separate", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.setFixedTime(new Date("2026-12-21T12:00:00Z"));
  await page.goto("/undergraduate.html?q=polimi");
  const guide = page.locator(".undergraduate-guide");
  const rows = page.locator(".undergraduate-window-row");
  await expect(guide.locator("li a")).toHaveCount(9);
  await expect(guide.locator("time, button")).toHaveCount(0);
  await expect(page.locator("#undergraduate-count")).toContainText("3 windows");
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText("Remaining places");
  await expect(rows.locator("time[datetime='2027-07-22']")).toBeVisible();
  await expect(guide.getByText("Industrial Engineering")).toHaveAttribute(
    "href",
    /polimi\.it\/.*\/industrial-engineering$/,
  );
  await page.locator("#mobile-status").selectOption("open");
  await expect(guide).toHaveCount(0);
  await expect(page.locator("#undergraduate-empty")).toBeVisible();
  await page.locator("#mobile-status").selectOption("all");
  await page.locator("#language-toggle").click();
  await page.locator("#undergraduate-search").fill("建筑设计");
  await expect(guide.locator("li a")).toHaveCount(1);
  await expect(guide.getByText("建筑设计")).toHaveAttribute(
    "href",
    /polimi\.it\/.*\/architectural-design$/,
  );
  await expect(rows).toHaveCount(0);
  await expect(page.locator("#undergraduate-count")).toContainText("0 个窗口");
  await expect(page.locator("#undergraduate-empty")).toBeHidden();
  await page.locator("#undergraduate-search").fill("米兰理工");
  await page.locator('[data-board-mode="deadline"]').click();
  await page.reload();
  await expect(rows).toHaveCount(3);
  await expect(page.locator(".deadline-divider")).toHaveCount(3);
  await expect(guide).toHaveCount(1);
  await expect(guide).toContainText("交互设计");
  await expect(rows.first()).toContainText("余位补录");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});

test("Italian schools distinguish admission guides, remaining places and pre-selection", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-country").selectOption("Italy");
  const parents = page.locator(".university-group-parent");
  const polimi = parents.filter({ hasText: "Politecnico di Milano" });
  await expect(polimi).toContainText("Remaining places only");
  await polimi.locator("button").click();
  await expect(page.locator(".undergraduate-guide-row li")).toHaveCount(9);
  const sapienza = parents.filter({ hasText: "Sapienza" });
  await expect(sapienza).toContainText("Pre-selection only");
  await sapienza.locator("button").click();
  await expect(
    page
      .locator(".undergraduate-window-row")
      .filter({ hasText: "Pre-selection only" }),
  ).toHaveCount(7);
  await page.locator("#undergraduate-region").selectOption("Asia");
  await expect(page.locator(".undergraduate-guide")).toHaveCount(0);
});

test("mobile visitors can switch to the undergraduate board and expand a school", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.setFixedTime(new Date("2026-11-20T12:00:00Z"));
  await page.goto("/");
  await page.getByRole("link", { name: "Undergraduate", exact: true }).click();
  await expect(page).toHaveURL(/\/undergraduate\.html$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Undergraduate application tracker",
  );
  const rows = page.locator(".undergraduate-table tbody tr");
  const imperial = rows.filter({
    has: page.getByRole("link", {
      name: "Imperial College London",
      exact: true,
    }),
  });
  await expect(imperial).toContainText("International applicants eligible");
  await expect(imperial).toContainText("UCAS equal consideration");
  await expect(imperial.locator(".rank-prefix")).toHaveText("QS");
  await expect(imperial.locator("time").last()).toHaveAttribute(
    "datetime",
    "2027-01-13",
  );
  await expect(imperial.locator("time").last()).toHaveText("13 Jan 2027");
  await page.locator("#mobile-status").selectOption("open");
  await expect(
    page.getByText("Computer Science BA", { exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Switch language" }).click();
  await page.locator("#undergraduate-search").fill("伦敦大学学院");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("伦敦大学学院");
  const toggle = rows.first().locator(".university-group-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toBeFocused();
  const projects = page.locator(".university-group-child");
  await expect(projects).toHaveCount(2);
  await expect(projects.first().getByText("国际生可申请")).toBeVisible();
  await expect(
    projects.first().locator('time[datetime="2026-09-01"]'),
  ).toBeVisible();
  await expect(
    projects.first().getByRole("link", { name: "官方日期 ↗" }),
  ).toHaveAttribute("href", /www\.ucl\.ac\.uk/);
  await expect(
    page.getByRole("link", { name: "硕士", exact: true }),
  ).toBeVisible();
});

test("wide undergraduate board shares the tracker sidebar and ranked table", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/undergraduate.html");
  const table = page.locator(".undergraduate-table");
  await expect(table).toBeVisible();
  const sidebar = await page.locator(".tracker-sidebar").boundingBox();
  const results = await page.locator(".tracker-results").boundingBox();
  expect(sidebar.x + sidebar.width).toBeLessThan(results.x);
  await expect(
    table.getByRole("columnheader", { name: /QS rank/ }),
  ).toHaveAttribute("aria-sort", "ascending");
  const ranks = (await table.locator("tbody .rank-cell").allTextContents()).map(
    (rank) => Number(rank.replace(/^[#=]/, "")),
  );
  expect(ranks).toEqual([...ranks].sort((a, b) => a - b));
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.locator(".group-heading h3")).toBeFocused();
  await page.locator("#undergraduate-region").selectOption("Europe");
  await expect(
    page.getByRole("button", { name: "Previous page" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("combobox", { name: "Country or territory" }),
  ).toBeVisible();
  await expect(
    table.getByRole("link", { name: "Harvard University", exact: true }),
  ).toHaveCount(0);
  await page.locator("#undergraduate-search").fill("UCL");
  await expect(table.locator("tbody tr")).toHaveCount(1);
  await page
    .getByRole("button", { name: "Expand schools on this page" })
    .click();
  await expect(table.locator(".university-group-child")).toHaveCount(2);
  await page.getByRole("button", { name: "Collapse all" }).click();
  await expect(table.locator(".university-group-child")).toHaveCount(0);
});

test("exact undergraduate school searches avoid substrings in programme names", async ({
  page,
}) => {
  await page.goto("/undergraduate.html");
  const search = page.locator("#undergraduate-search");
  const schools = page.locator(".undergraduate-table .school-link");
  const programmes = page.locator(".undergraduate-table .program-link");
  await search.fill("  uCl  ");
  await expect(schools).toHaveText(["UCL"]);
  await search.fill("Nuclear");
  await expect(
    programmes.filter({ hasText: "Materials with Nuclear Engineering" }),
  ).toBeVisible();
  await search.fill("J5H8");
  await expect(page.locator(".university-group-toggle")).toHaveCount(1);
  await expect(page.locator(".university-group-child .school-link")).toHaveText(
    ["Imperial College London"],
  );
  await expect(programmes).toHaveText([
    "Materials with Nuclear Engineering MEng (UCAS J5H8)",
  ]);
  await search.fill("莱顿大学");
  await expect(schools).toHaveText(["Leiden University"]);
});

test("mobile undergraduate pagination keeps all windows for each school together", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/undergraduate.html");
  // Traverse every page without waiting for a full smooth scroll between clicks.
  await page.addStyleTag({ content: "html { scroll-behavior: auto }" });
  const response = await page.request.get(
    "/data/undergraduate-applications.json",
  );
  const records = await response.json();
  const schools = new Set(records.map(({ school }) => school));
  const table = page.locator(".undergraduate-table");
  const schoolLinks = table.locator(
    "tbody tr:not(.university-group-child) .school-link",
  );
  const range = page.locator(".pagination-summary");
  const previous = page.getByRole("button", { name: "Previous page" });
  const next = page.getByRole("button", { name: "Next page" });

  await expect(previous).toBeDisabled();
  await expect(schoolLinks).toHaveCount(20);
  await table.locator(".university-group-toggle").first().click();
  await expect(table.locator(".university-group-child").first()).toBeVisible();
  await expect(schoolLinks).toHaveCount(20);
  await expect(range).toHaveText(`1-20 / ${schools.size}`);

  const seen = [];
  for (let offset = 0; offset < schools.size; offset += 20) {
    const end = Math.min(offset + 20, schools.size);
    await expect(range).toHaveText(`${offset + 1}-${end} / ${schools.size}`);
    await expect(schoolLinks).toHaveCount(end - offset);
    seen.push(...(await schoolLinks.allTextContents()));
    if (end < schools.size) await next.click();
  }
  expect(seen).toHaveLength(schools.size);
  expect(new Set(seen)).toEqual(schools);
  await expect(next).toBeDisabled();
  await expect(page.locator(".group-heading h3")).toBeHidden();
  await expect(page.locator("#undergraduate-count")).toBeFocused();
  await previous.click();
  await expect(schoolLinks).toHaveCount(20);
  await expect(table.locator(".university-group-child")).toHaveCount(0);
  await page.getByRole("button", { name: "Switch language" }).click();
  await expect(page.getByRole("button", { name: "下一页" })).toBeEnabled();
  await page.locator("#undergraduate-search").fill("EDHEC");
  await expect(schoolLinks).toHaveCount(1);
  await expect(range).toHaveCount(0);
  await page.locator("#undergraduate-search").clear();
  await expect(range).toHaveText(`1-20 / ${schools.size}`);
});

test("undergraduate country choices follow the region and filter schools", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/undergraduate.html");
  const region = page.locator("#undergraduate-region");
  const country = page.locator("#undergraduate-country");
  const schools = page.locator(".undergraduate-table .school-link");
  const search = page.locator("#undergraduate-search");

  await expect(country.locator('option[value="Canada"]')).toHaveCount(1);
  await page.locator("#mobile-filter-toggle").click();
  await region.selectOption("Europe");
  await expect(country.locator('option[value="Canada"]')).toHaveCount(0);
  await expect(country.locator('option[value="France"]')).toHaveCount(1);
  await page.locator("#mobile-filter-apply").click();
  await page.getByRole("button", { name: "Next page" }).click();
  await page.locator("#mobile-filter-toggle").click();
  await country.selectOption("United Kingdom");
  await expect(page.locator(".pagination-summary")).toHaveText(/^1-20 \/ /);

  await country.selectOption("France");
  await expect(schools.filter({ hasText: "HEC Paris" })).toBeVisible();
  await expect(schools.filter({ hasText: "University of Oxford" })).toHaveCount(
    0,
  );
  await page.locator("#mobile-filter-apply").click();
  await search.fill("EDHEC");
  await expect(schools).toHaveText(["EDHEC Business School"]);
  await search.clear();
  await page.locator("#mobile-filter-toggle").click();
  await region.selectOption("all");
  await expect(country).toHaveValue("France");
  await page.locator("#mobile-filter-apply").click();
  await page.getByRole("button", { name: "Switch language" }).click();
  await page.locator("#mobile-filter-toggle").click();
  await expect(country).toHaveAccessibleName("国家或地区");
  await expect(country.locator("option:checked")).toHaveText("法国");
  await region.selectOption("Asia");
  await expect(country).toHaveValue("all");
  await expect(country.locator('option[value="France"]')).toHaveCount(0);
  await expect(country.locator('option[value="Japan"]')).toHaveText("日本");
  await expect(schools.filter({ hasText: "EDHEC" })).toHaveCount(0);
  await page.locator("#mobile-filter-apply").click();

  await page.setViewportSize({ width: 820, height: 900 });
  for (const filter of await page.locator(".primary-filter-row select").all()) {
    const bounds = await filter.boundingBox();
    expect(bounds?.width).toBeGreaterThan(100);
  }
});

test("undergraduate locations group country aliases and support Chinese search", async ({
  page,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.goto("/undergraduate.html");
  const country = page.locator("#undergraduate-country");
  const search = page.locator("#undergraduate-search");
  const schools = page.locator(".university-group-parent .school-link");
  await expect(country.locator('option[value="Estonia"]')).toHaveText(
    "爱沙尼亚",
  );
  await expect(country.locator('option[value="Latvia"]')).toHaveText(
    "拉脱维亚",
  );
  await expect(country.locator('option[value="Macao"]')).toHaveText("中国澳门");
  await search.fill("爱沙尼亚");
  await expect(schools.filter({ hasText: "塔林理工大学" })).toBeVisible();
  await search.fill("拉脱维亚");
  await expect(schools.filter({ hasText: "里加斯特拉金什大学" })).toBeVisible();
  await expect(
    country.locator('option[value="China"], option[value="Hong Kong"]'),
  ).toHaveCount(0);
  await country.selectOption({ label: "中国大陆" });
  await search.fill("厦门大学");
  await expect(schools).toHaveText(["厦门大学"]);
  await search.fill("北京大学");
  await expect(schools).toHaveText(["北京大学"]);
  await country.selectOption({ label: "中国香港" });
  await search.clear();
  await expect(schools.filter({ hasText: "香港教育大学" })).toBeVisible();
  await expect(schools.filter({ hasText: "香港科技大学" })).toBeVisible();
});

test("UCAS windows show the submission dates and the official application route", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-21T12:00:00Z"));
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-search").fill("University of Bath");
  await page.getByRole("button", { name: /Open now/ }).click();
  const rows = page.locator(".undergraduate-window-row");
  await expect(rows).toHaveCount(0);
  const toggle = page.locator(".university-group-toggle");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(toggle).toBeFocused();
  const course = rows.filter({ hasText: "UCAS C121" });
  await expect(course).toHaveCount(1);
  await expect(course.locator(".program-link")).toHaveAttribute(
    "href",
    /bath\.ac\.uk\/courses\/undergraduate-2027\/.*accounting-and-finance-with-work-placement/,
  );
  const row = rows.filter({ hasText: "Standard undergraduate UCAS entry" });
  await expect(row).toHaveCount(1);
  await expect(row.getByText(/UCAS equal consideration/)).toBeVisible();
  await expect(row.locator('time[datetime="2026-09-01"]')).toBeVisible();
  await expect(row.locator('time[datetime="2027-01-13"]')).toBeVisible();
  await expect(
    row.getByRole("link", { name: "Apply ↗", exact: true }),
  ).toHaveAttribute(
    "href",
    "https://www.bath.ac.uk/guides/applying-for-an-undergraduate-course/",
  );
  await expect(
    row.getByRole("link", { name: "Official dates ↗" }),
  ).toHaveAttribute("href", /bath\.ac\.uk\/corporate-information\//);
  await expect(
    row.getByRole("link", { name: "Submission dates ↗" }),
  ).toHaveAttribute("href", /ucas\.com\/events\//);
});

test("a UCAS deadline can be added to Google Calendar or Outlook", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-search").fill("University of Bath");
  await page.locator(".university-group-toggle").click();
  const row = page
    .locator(".undergraduate-window-row")
    .filter({ hasText: "Standard undergraduate UCAS entry" });
  await expect(
    row.getByText("UCAS equal-consideration deadline"),
  ).toBeVisible();
  await row.locator(".calendar-menu-trigger").click();
  const googleLink = row.getByRole("link", { name: "Google Calendar" });
  await expect(googleLink).toBeInViewport();
  const google = new URL(await googleLink.getAttribute("href"));
  expect(google.searchParams.get("text")).toContain(
    "UCAS equal-consideration deadline",
  );
  expect(google.searchParams.get("dates")).toBe("20270113/20270114");
  expect(google.searchParams.get("details")).toContain("Fall 2027");
  expect(google.searchParams.get("details")).toContain(
    "https://www.bath.ac.uk/guides/applying-for-an-undergraduate-course/",
  );
  expect(google.searchParams.get("details")).toContain(
    "https://www.bath.ac.uk/corporate-information/",
  );
  const outlook = new URL(
    await row
      .getByRole("link", { name: "Outlook Calendar" })
      .getAttribute("href"),
  );
  expect(outlook.searchParams.get("allday")).toBe("true");
  expect(outlook.searchParams.get("startdt")).toBe("2027-01-13T00:00:00Z");
  expect(outlook.searchParams.get("subject")).toBe(
    google.searchParams.get("text"),
  );
});

test("mobile visitors can download a Chinese undergraduate calendar event", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/undergraduate.html");
  await page.getByRole("button", { name: "Switch language" }).click();
  await page.locator("#undergraduate-search").fill("巴斯大学");
  await page.locator(".university-group-toggle").click();

  const row = page
    .locator(".undergraduate-window-row")
    .filter({ hasText: "本科 UCAS 常规申请" });
  const calendar = row.locator(".calendar-menu-trigger");
  await expect(calendar).toHaveAccessibleName("添加日历");
  await calendar.click();
  const downloadButton = row.getByRole("button", { name: "下载 ICS 日历文件" });
  const downloadPromise = page.waitForEvent("download");
  await downloadButton.click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe(
    "university-of-bath-standard-ucas-2027-equal-consideration-deadline.ics",
  );
  const contents = await readFile(await download.path(), "utf8");
  expect(contents).toContain("DTSTART;VALUE=DATE:20270113");
  expect(contents).toContain("DTEND;VALUE=DATE:20270114");
  expect(contents).toMatch(/SUMMARY:巴斯大学 .*UCAS 同等审理截止日期/);
  expect(contents).toContain("具体截止时间和时区请以官网为准。");
  await expect(calendar).toBeFocused();
});

test("CUHK separates the Advance Offer Round from the Medicine deadline", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-21T12:00:00Z"));
  await page.goto("/undergraduate.html");
  await page
    .locator("#undergraduate-search")
    .fill("Chinese University of Hong Kong");
  await page.getByRole("button", { name: /Deadline passed/ }).click();
  await page.locator(".university-group-toggle").click();

  const rows = page.locator(".undergraduate-window-row");
  await expect(rows).toHaveCount(1);
  await expect(rows.getByText(/Advance Offer Round/)).toBeVisible();
  await expect(rows.getByText(/excluding Medicine/)).toBeVisible();
  await expect(rows.locator('time[datetime="2026-11-12"]')).toBeVisible();
  await page.locator(".university-group-toggle").click();

  await page.getByRole("button", { name: /Open now/ }).click();
  await page.locator(".university-group-toggle").click();
  const medicine = rows.filter({ hasText: "Medicine MBChB" });
  await expect(medicine.getByText(/Regular Round/)).toBeVisible();
  await expect(medicine.locator('time[datetime="2026-10-02"]')).toBeVisible();
  await expect(medicine.locator('time[datetime="2027-01-07"]')).toBeVisible();
});

test("KAIST windows distinguish spring and fall undergraduate admissions", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-21T12:00:00Z"));
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-search").fill("KAIST");
  const intake = page.locator("#undergraduate-intake");
  const rows = page.locator(".undergraduate-window-row");

  await intake.selectOption("Spring 2027");
  await page.locator(".university-group-toggle").click();
  await expect(rows).toHaveCount(1);
  await expect(rows.getByText("Spring 2027 · Early Round")).toBeVisible();
  await expect(rows.locator('time[datetime="2026-10-22"]')).toBeVisible();

  await intake.selectOption("Fall 2027");
  await page.getByRole("button", { name: /Open now/ }).click();
  await expect(rows).toHaveCount(1);
  await expect(rows.getByText("Fall 2027 · Regular Round")).toBeVisible();
  await expect(rows.locator('time[datetime="2026-11-10"]')).toBeVisible();
  await expect(rows.locator('time[datetime="2027-01-14"]')).toBeVisible();
});

test("Helsinki keeps the SAT or ACT and diploma application windows separate", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2027-01-06T12:00:00Z"));
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-search").fill("University of Helsinki");

  const rows = page.locator(".undergraduate-window-row");
  await page.getByRole("button", { name: /Open now/ }).click();
  await page.locator(".university-group-toggle").click();
  await expect(rows).toHaveCount(1);
  await expect(rows.getByText(/Admission Group 1, SAT or ACT/)).toBeVisible();
  await expect(rows.locator('time[datetime="2027-01-05"]')).toBeVisible();
  await expect(rows.locator('time[datetime="2027-01-19"]')).toBeVisible();

  await page.getByRole("button", { name: /Future/ }).click();
  await expect(rows).toHaveCount(1);
  await expect(
    rows.getByText(/Admission Group 2, eligible diploma/),
  ).toBeVisible();
  await expect(rows.locator('time[datetime="2027-03-09"]')).toBeVisible();
  await expect(rows.locator('time[datetime="2027-03-23"]')).toBeVisible();
  await expect(
    rows.getByRole("link", { name: "International eligibility ↗" }),
  ).toHaveAttribute(
    "href",
    /helsinki\.fi\/.+\/required-application-enclosures$/,
  );
});

test("French bachelor rounds show their own deadlines in both languages", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-21T12:00:00Z"));
  await page.goto("/undergraduate.html");
  await page
    .locator("#undergraduate-search")
    .fill("Institut Polytechnique de Paris");
  await page.locator(".university-group-toggle").click();

  const rows = page.locator(".undergraduate-window-row");
  await expect(rows).toHaveCount(3);
  const thirdRound = rows.filter({
    has: page.locator('time[datetime="2027-02-08"]'),
  });
  await expect(thirdRound.getByText("Fall 2027 · Third round")).toBeVisible();
  await expect(thirdRound.locator('time[datetime="2027-01-07"]')).toBeVisible();

  await page.getByRole("button", { name: "Switch language" }).click();
  await expect(thirdRound.getByText("2027 年秋季 · 第三轮")).toBeVisible();
});

test("EDHEC shows the later international BBA rounds with their own dates", async ({
  page,
}) => {
  await page.goto("/undergraduate.html");
  await page.locator("#undergraduate-search").fill("EDHEC");
  await page.locator(".university-group-toggle").click();
  const rows = page.locator(".undergraduate-window-row");
  await expect(rows).toHaveCount(5);

  const fourthRound = rows.filter({ hasText: "Fourth round" });
  await expect(
    fourthRound.locator('time[datetime="2027-02-16"]'),
  ).toBeVisible();
  await expect(
    fourthRound.locator('time[datetime="2027-04-01"]'),
  ).toBeVisible();

  await page.getByRole("button", { name: "Switch language" }).click();
  const fifthRound = rows.filter({ hasText: "第五轮" });
  await expect(fifthRound.locator('time[datetime="2027-04-06"]')).toBeVisible();
  await expect(fifthRound.locator('time[datetime="2027-06-08"]')).toBeVisible();
});

test("a programme search opens the matching school and clearing restores summaries", async ({
  page,
}) => {
  await page.goto("/undergraduate.html");
  await page
    .locator("#undergraduate-search")
    .fill("Economics, Finance and Data Science");
  await expect(
    page.locator(".university-group-child .program-link").first(),
  ).toContainText("Economics, Finance and Data Science");
  await page.locator("#undergraduate-search").clear();
  await expect(page.locator(".university-group-parent")).toHaveCount(20);
  await expect(page.locator(".university-group-child")).toHaveCount(0);
});

test("undergraduate deadlines group and paginate by date within each status, preserving source links", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-21T12:00:00Z"));
  await page.goto("/undergraduate.html");
  const deadline = page.locator('[data-board-mode="deadline"]');
  await deadline.click();
  await expect(page).toHaveURL(/group=deadline/);
  await expect(deadline).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("#undergraduate-group-actions")).toBeHidden();
  await expect(page.locator(".university-group-parent")).toHaveCount(0);
  const open = page.locator(
    '#undergraduate-results .application-group[data-status="open"]',
  );
  const dividers = open.locator(".deadline-divider");
  await expect(dividers.first()).toBeVisible();
  const dates = await dividers.evaluateAll((list) =>
    list.map((row) => row.dataset.deadline),
  );
  expect(dates).toEqual([...new Set(dates)].sort());
  await expect(open.locator(".undergraduate-window-row")).toHaveCount(20);
  await open.getByRole("button", { name: "Next page" }).click();
  await expect(open.locator(".group-heading h3")).toBeFocused();
  await expect(open.locator("tbody tr").first()).toHaveClass(
    /deadline-divider/,
  );
  await expect(open.locator(".pagination-summary")).toHaveText(/^21-40 \/ /);
  await page.reload();
  await expect(deadline).toHaveAttribute("aria-pressed", "true");
  await page.locator("#undergraduate-search").fill("University of Bath");
  await expect(open.locator(".deadline-divider time")).toHaveAttribute(
    "datetime",
    "2027-01-13",
  );
  await expect(open.locator(".source-link").first()).toHaveAttribute(
    "href",
    /bath\.ac\.uk/,
  );
  await page.locator("#language-toggle").click();
  await expect(open.locator(".deadline-divider time")).toHaveText(
    "2027年1月13日",
  );
  await page.locator('[data-board-mode="school"]').click();
  await expect(page).not.toHaveURL(/group=deadline/);
  await expect(page.locator(".university-group-parent")).toHaveCount(1);
  await expect(page.locator(".deadline-divider")).toHaveCount(0);
});
