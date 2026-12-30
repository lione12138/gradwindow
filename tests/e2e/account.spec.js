import { expect, test } from "@playwright/test";
import {
  decodeRecordBundle,
  unpackTrackerIndex,
} from "../../web/frontend-data.js";

test("direct personal homepage entry opens login", async ({ page }) => {
  await page.goto("/#my-account");
  await page
    .getByRole("button", { name: "Sign in / create account", exact: true })
    .click();
  await expect(page.locator("#auth-panel")).toBeVisible();
  await expect(page.locator("#auth-password")).toBeVisible();
});

const reminderPath = "/me/deadline-reminders";
const progressPath = "/me/application-progress";
const materialsPath = "/me/application-materials";
const checklist = ".account-saved-project details.materials";
const stageSelector = '.account-saved-project select[name="stage"]';
const filterSelector = 'select[name="progress-filter"]';

async function accountFixture(page, reminders, progress, materials) {
  let favorites = [];
  const requests = [];
  const user = {
    id: "test-account",
    displayName: "Lin",
    targetIntake: "2027 秋季",
    country: "中国",
  };
  await page.context().addInitScript(() => {
    localStorage.setItem("gradwindow:language", "zh");
    Object.defineProperty(window, "GRADWINDOW_CONFIG", {
      get: () => ({ roadmapUrl: "https://account.test" }),
      set: () => {},
    });
  });
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );
  await page.context().route("https://account.test/**", async (route) => {
    const request = route.request();
    if (request.method() === "OPTIONS")
      return route.fulfill({
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": "*",
          "Access-Control-Allow-Headers": "*",
          "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH",
        },
      });
    const path = new URL(request.url()).pathname;
    const body = request.postDataJSON();
    const method = request.method();
    const authorization = request.headers().authorization;
    requests.push({ path, body, method, authorization });
    if (path === materialsPath) {
      const failed = materials?.fail?.delete(method);
      if (materials && !failed && method === "PUT") {
        const { itemKey, material, status } = body;
        if (materials.hold?.[material]) await materials.hold[material];
        const items = materials.rounds.get(itemKey) || {};
        if (status === "pending") delete items[material];
        else items[material] = status;
        if (Object.keys(items).length) materials.rounds.set(itemKey, items);
        else materials.rounds.delete(itemKey);
      }
      const rows = favorites
        .filter((key) => materials?.rounds.has(key))
        .map((itemKey) => ({ itemKey, items: materials.rounds.get(itemKey) }));
      return route.fulfill({
        status: !materials ? 404 : failed ? 503 : 200,
        json: {
          ok: !!materials && !failed,
          ...(method === "PUT" ? body : { materials: rows }),
        },
        headers: { "Access-Control-Allow-Origin": "*" },
      });
    }
    if (path === progressPath) {
      const failed = progress?.fail?.delete(method);
      if (progress?.hold) await progress.hold;
      if (progress && !failed && method === "PUT") {
        if (body.stage === "unmarked") progress.stages.delete(body.itemKey);
        else progress.stages.set(body.itemKey, body.stage);
      }
      const rows = favorites
        .filter((key) => progress?.stages.has(key))
        .map((itemKey) => ({ itemKey, stage: progress.stages.get(itemKey) }));
      return route.fulfill({
        status: !progress ? 404 : failed ? 503 : 200,
        json: {
          ok: !!progress && !failed,
          ...(method === "PUT" ? body : { progress: rows }),
        },
        headers: { "Access-Control-Allow-Origin": "*" },
      });
    }
    if (path === reminderPath) {
      const failed = reminders?.fail?.delete(method);
      if (reminders && !failed && method === "PUT")
        Object.assign(reminders, body);
      return route.fulfill({
        status: !reminders ? 404 : failed ? 503 : 200,
        json: {
          ok: !!reminders && !failed,
          scope: reminders?.scope,
          language: reminders?.language,
        },
        headers: { "Access-Control-Allow-Origin": "*" },
      });
    }
    if (path === "/me/favorites") favorites = body.favorites;
    if (path === "/me" && request.method() === "PATCH")
      Object.assign(user, body);
    await route.fulfill({
      json: { ok: true, user, token: "test-session", favorites },
      headers: { "Access-Control-Allow-Origin": "*" },
    });
  });
  // The guest homepage can start with summaries. Account fixtures need
  // complete round IDs even before the test has restored a session.
  const board = page.request.get("/data/frontend-start-zh.json");
  await page.goto("/");
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
  const { records, universities } = unpackTrackerIndex(
    await (await board).json(),
  ).index;
  const rounds = decodeRecordBundle(records, universities)
    .filter(
      (item) =>
        item.dataStatus === "official" && item.trustStatus === "current",
    )
    .slice(0, progress?.count || 1);
  const saved = [
    ...rounds.map((record) => `window:${record.id}`),
    `university:${rounds[0].universityId}`,
  ];
  favorites = saved;
  return { requests, saved, records: rounds };
}

async function restoreSession(page) {
  await page.evaluate(() =>
    localStorage.setItem("gradwindow:authToken", "test-session"),
  );
  await page.reload();
  await expect(page.locator("#auth-toggle")).toHaveText("个人主页");
}

async function signedInBoard(page, settings) {
  const { requests } = await accountFixture(page, settings);
  await restoreSession(page);
  return () => requests.filter((request) => request.path === reminderPath);
}

test("an urgent round links to the saved programme and leaves both groups on submission", async ({
  page,
}) => {
  const rounds = new Map();
  const { saved, records, requests } = await accountFixture(
    page,
    null,
    { stages: new Map() },
    { rounds },
  );
  const record = records[0];
  const last = new Date(record.closesAt + "T12:00:00");
  if (record.deadlineSemantics === "before") last.setDate(last.getDate() - 1);
  if (record.cutoffTime)
    last.setTime(Date.parse(record.closesAt + "T" + record.cutoffTime) - 60000);
  rounds.set(saved[0], { references: "ready" });
  await page.clock.setFixedTime(last);
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const focus = page.locator("#account-focus");
  const due = focus.locator("[data-focus-group=due]");
  const materials = focus.locator("[data-focus-group=materials]");
  await expect(materials).toContainText("1");
  await expect(due).toHaveAttribute("aria-pressed", "true");
  await expect(due).toContainText("1");
  await focus.locator("button[data-focus-key]").click();
  await expect(
    page.locator(".account-saved-project .account-programme-title"),
  ).toBeFocused();
  await page.locator(stageSelector).selectOption("submitted");
  await expect(due).toContainText("0");
  await expect(materials).toContainText("0");
  await expect(page.locator(checklist + " summary")).toContainText("1/8");
  expect(requests.filter((r) => r.method === "PUT").map((r) => r.path)).toEqual(
    [progressPath],
  );
});

test("waiting shortcuts reach rounds beyond the current filter and page", async ({
  page,
}) => {
  const stages = new Map();
  const { saved, requests } = await accountFixture(
    page,
    null,
    { stages, count: 13 },
    { rounds: new Map() },
  );
  stages.set(saved[0], "preparing");
  for (const key of saved.slice(9, 13)) stages.set(key, "waiting");
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const target = page.locator(`${stageSelector}[data-item-key="${saved[12]}"]`);
  await expect(page.locator(stageSelector)).toHaveCount(12);
  await expect(target).toHaveCount(0);
  await page.locator(filterSelector).selectOption("preparing");
  await expect(page.locator(stageSelector)).toHaveCount(1);
  const focus = page.locator("#account-focus");
  const waiting = focus.locator("button[data-focus-group=waiting]");
  await expect(waiting).toContainText("4");
  await waiting.click();
  await expect(waiting).toHaveAttribute("aria-pressed", "true");
  await expect(focus.locator("button[data-focus-key]")).toHaveCount(3);
  await focus.locator("button[data-focus-more]").click();
  await expect(focus.locator("button[data-focus-key]")).toHaveCount(4);
  await focus.locator(`button[data-focus-key="${saved[12]}"]`).click();
  await expect(page).toHaveURL(/#my-account$/);
  await expect(target).toBeFocused();
  await expect(target).toHaveValue("waiting");
  await target.selectOption("admitted");
  await expect(waiting).toContainText("3");
  expect(requests.filter((r) => r.method === "PUT").map((r) => r.body)).toEqual(
    [{ itemKey: saved[12], stage: "admitted" }],
  );
});

test("materials shortcuts open the right checklist and update without extra reads", async ({
  page,
}) => {
  const stages = new Map();
  const rounds = new Map();
  const { saved, records, requests } = await accountFixture(
    page,
    null,
    { stages, count: 5 },
    { rounds },
  );
  await page.clock.setFixedTime(new Date(records[0].opensAt + "T12:00:00Z"));
  rounds.set(saved[0], {
    degree: "ready",
    language: "skip",
    test: "skip",
    references: "skip",
    statement: "ready",
    cv: "ready",
    portfolio: "skip",
  });
  ["submitted", "waiting", "admitted"].forEach((stage, i) => {
    stages.set(saved[i + 1], stage);
    rounds.set(saved[i + 1], { cv: "ready" });
  });
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const focus = page.locator("#account-focus");
  const group = focus.locator("button[data-focus-group=materials]");
  await expect(group).toContainText("1");
  await group.click();
  await expect(group).toHaveAttribute("aria-pressed", "true");
  await focus.locator(`button[data-focus-key="${saved[0]}"]`).click();
  const list = page.locator(checklist).first();
  await expect(list).toHaveJSProperty("open", true);
  const skip = list.locator("button[data-skip=transcript]");
  await skip.click();
  await expect(group).toContainText("0");
  await skip.click();
  await expect(group).toContainText("1");
  await list.locator("input[value=transcript]").click();
  await expect(group).toContainText("0");
  await expect(list.locator("summary")).toContainText("4/4");
  for (const path of [progressPath, materialsPath]) {
    expect(
      requests.filter((r) => r.path === path && r.method === "GET"),
    ).toHaveLength(1);
  }
  expect(
    requests
      .filter((r) => r.method === "PUT")
      .map((r) => [r.path, r.body.status]),
  ).toEqual([
    [materialsPath, "skip"],
    [materialsPath, "pending"],
    [materialsPath, "ready"],
  ]);
});

test("unavailable priority counts stay disabled until the underlying reads recover", async ({
  page,
}) => {
  const stages = new Map();
  const rounds = new Map();
  const { saved, records } = await accountFixture(
    page,
    null,
    { stages, count: 2, fail: new Set(["GET"]) },
    { rounds, fail: new Set(["GET"]) },
  );
  await page.clock.setFixedTime(new Date(records[0].opensAt + "T12:00:00Z"));
  stages.set(saved[1], "waiting");
  rounds.set(saved[0], { cv: "skip" });
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const focus = page.locator("#account-focus");
  const waiting = focus.locator("button[data-focus-group=waiting]");
  const materials = focus.locator("button[data-focus-group=materials]");
  const progressRetry = page.locator('.account-card p[role="alert"] + button');
  await expect(progressRetry).toBeVisible();
  for (const group of [
    waiting,
    materials,
    focus.locator("button[data-focus-group=due]"),
  ]) {
    await expect(group).toBeDisabled();
    await expect(group).not.toContainText(/\b0\b/);
  }
  await progressRetry.click();
  await expect(waiting).toBeEnabled();
  await expect(waiting).toContainText("1");
  const retry = page.locator(".materials-error button");
  await expect(retry).toBeVisible();
  await expect(materials).toBeDisabled();
  await expect(materials).not.toContainText("0");
  await retry.click();
  await expect(materials).toBeEnabled();
  await expect(materials).toContainText("1");
});

test("materials are private to a saved round and do not change its stage or alerts", async ({
  page,
}) => {
  const chunks = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname.endsWith("/application-materials.js"))
      chunks.push(r.url());
  });
  const rounds = new Map();
  const stages = new Map();
  const { saved, requests } = await accountFixture(
    page,
    { scope: "rounds", language: "zh" },
    { stages, count: 2 },
    { rounds },
  );
  stages.set(saved[0], "preparing");
  rounds.set(saved[0], { cv: "skip" });
  rounds.set(saved[1], { statement: "ready", cv: "ready" });
  await restoreSession(page);
  expect(requests.some((r) => r.path === materialsPath)).toBe(false);
  expect(chunks).toHaveLength(0);
  await page.locator("#auth-toggle").click();
  const lists = page.locator(checklist);
  const first = lists.first();
  const summary = first.locator("summary");
  const transcript = first.locator(
    'input[type="checkbox"][value="transcript"]',
  );
  await expect(lists).toHaveCount(2);
  expect(chunks).toHaveLength(1);
  await expect(summary).toContainText("0/7");
  await expect(lists.last().locator("summary")).toContainText("2/8");
  await summary.click();
  await transcript.click();
  await expect(summary).toContainText("1/7");
  await page.reload();
  await expect(summary).toContainText("1/7");
  await expect(lists.last().locator("summary")).toContainText("2/8");
  await summary.click();
  await expect(transcript).toBeChecked();
  await transcript.click();
  await expect(summary).toContainText("0/7");
  await expect(page.locator(stageSelector).first()).toHaveValue("preparing");
  expect(
    requests.filter((r) => r.method === "PUT").map((r) => [r.path, r.body]),
  ).toEqual(
    ["ready", "pending"].map((status) => [
      materialsPath,
      { itemKey: saved[0], material: "transcript", status },
    ]),
  );
  expect(
    requests
      .filter((r) => r.path === materialsPath)
      .every((r) => r.authorization === "Bearer test-session"),
  ).toBe(true);
});

test("two materials save out of order and the active checkbox keeps keyboard focus", async ({
  page,
}) => {
  let release;
  const transcript = new Promise((resolve) => (release = resolve));
  const { requests } = await accountFixture(
    page,
    null,
    { stages: new Map() },
    {
      rounds: new Map(),
      hold: { transcript },
    },
  );
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const list = page.locator(checklist);
  const summary = list.locator("summary");
  const first = list.locator("input[value=transcript]");
  const second = list.locator("input[value=references]");
  await summary.click();
  try {
    await first.press("Space");
    await expect(first).toBeFocused();
    await first.press("Space");
    await expect(first).toBeChecked();
    await second.press("Space");
    await expect(summary).toContainText("1/8");
    await expect(second).toBeFocused();
  } finally {
    release();
  }
  await expect(summary).toContainText("2/8");
  await expect(second).toBeFocused();
  expect(
    requests.filter((r) => r.method === "PUT").map((r) => r.body.material),
  ).toEqual(["transcript", "references"]);
  await page.reload();
  await expect(summary).toContainText("2/8");
});

test("skipping the last material and restoring it updates both tabs", async ({
  page,
}) => {
  const rounds = new Map();
  const { saved } = await accountFixture(
    page,
    null,
    { stages: new Map() },
    { rounds },
  );
  rounds.set(saved[0], {
    degree: "skip",
    language: "skip",
    test: "skip",
    references: "skip",
    statement: "skip",
    cv: "skip",
    portfolio: "skip",
  });
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const other = await page.context().newPage();
  await other.goto("/#my-account");
  const list = page.locator(checklist);
  const summary = list.locator("summary");
  const copy = other.locator(checklist).locator("summary");
  await expect(copy).toContainText("0/1");
  await summary.click();
  const skip = list.locator('button[data-skip="transcript"]');
  await skip.click();
  await expect(summary).toContainText("全部跳过");
  await expect(copy).toContainText("全部跳过");
  await skip.click();
  await expect(copy).toContainText("0/1");
  await page
    .getByRole("button", { name: "账号设置", exact: true })
    .first()
    .click();
  await page.locator("#auth-logout-button").click();
  await expect(other.locator("#my-account")).toContainText(
    "登录后查看你的个人主页",
  );
  await expect(other.locator(checklist)).toHaveCount(0);
});

test("materials retry restores server values after a failed read or write", async ({
  page,
}) => {
  const rounds = new Map();
  const { saved, requests } = await accountFixture(
    page,
    null,
    { stages: new Map() },
    { rounds, fail: new Set(["GET", "PUT"]) },
  );
  rounds.set(saved[0], { references: "ready" });
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const retry = page.locator(".materials-error button, button.materials-error");
  await retry.click();
  const list = page.locator(checklist);
  const summary = list.locator("summary");
  await expect(summary).toContainText("1/8");
  await summary.click();
  await list.locator('input[value="references"]').click();
  await retry.click();
  await expect(summary).toContainText("1/8");
  expect(
    requests.filter((r) => r.path === materialsPath).map((r) => r.method),
  ).toEqual(["GET", "GET", "PUT", "GET"]);
});

test("progress filters all saved rounds before pagination and edits only the selected one", async ({
  page,
}) => {
  const stages = new Map();
  const { saved, requests } = await accountFixture(page, null, {
    stages,
    count: 13,
  });
  const progressRequests = () =>
    requests.filter((r) => r.path === progressPath);
  stages.set(saved[12], "preparing");
  await restoreSession(page);
  expect(progressRequests()).toEqual([]);
  await page.locator("#auth-toggle").click();
  const stage = page.locator(stageSelector);
  const filter = page.locator(filterSelector);
  await expect(filter).toHaveValue("all");
  await expect(stage).toHaveCount(12);
  await filter.selectOption("preparing");
  await expect(stage).toHaveValue("preparing");
  expect(progressRequests().map((r) => r.method)).toEqual(["GET"]);
  await stage.selectOption("submitted");
  await expect(stage).toHaveCount(0);
  await expect(filter).toHaveValue("preparing");
  await filter.selectOption("submitted");
  await expect(stage).toHaveValue("submitted");
  await page.reload();
  await filter.selectOption("submitted");
  await expect(stage).toHaveValue("submitted");
  expect(
    progressRequests()
      .filter((r) => r.method === "PUT")
      .map((r) => r.body),
  ).toEqual([{ itemKey: saved[12], stage: "submitted" }]);
  expect(
    progressRequests().every((r) => r.authorization === "Bearer test-session"),
  ).toBe(true);
});

test("another account tab sees an updated round and its reset", async ({
  page,
}) => {
  await accountFixture(page, null, { stages: new Map() });
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const other = await page.context().newPage();
  await other.goto("/#my-account");
  const stage = page.locator(stageSelector);
  const copy = other.locator(stageSelector);
  await expect(copy).toHaveValue("unmarked");
  await stage.selectOption("waiting");
  await expect(copy).toHaveValue("waiting");
  await copy.selectOption("unmarked");
  await expect(stage).toHaveValue("unmarked");
  await page.reload();
  await expect(stage).toHaveValue("unmarked");
  await page
    .getByRole("button", { name: "账号设置", exact: true })
    .first()
    .click();
  await page.locator("#auth-logout-button").click();
  await expect(other.locator("#my-account")).toContainText(
    "登录后查看你的个人主页",
  );
  await expect(copy).toHaveCount(0);
});

test("removing a round pauses progress until the favourite is synced again", async ({
  page,
}) => {
  const stages = new Map();
  const { saved } = await accountFixture(page, null, { stages });
  stages.set(saved[0], "admitted");
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const field = page.locator(stageSelector);
  await expect(field).toHaveValue("admitted");
  await page.locator(".account-saved-project .text-button").last().click();
  await expect(field).toHaveCount(0);
  await expect(page.locator("#account-sync-status")).toContainText(
    "收藏会在你的设备之间同步",
  );
  await page.goto("/#round-" + saved[0].slice(7));
  const toggle = page.locator("#window-detail-header-actions .favorite-button");
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await toggle.click();
  await page.goto("/#my-account");
  await expect(field).toHaveValue("admitted");
});

test("retry reads the last saved progress after a failed load or save", async ({
  page,
}) => {
  const stages = new Map();
  const { saved, requests } = await accountFixture(page, null, {
    stages,
    fail: new Set(["GET", "PUT"]),
  });
  stages.set(saved[0], "waiting");
  await restoreSession(page);
  await page.locator("#auth-toggle").click();
  const retry = page.getByRole("button", { name: "重新加载", exact: true });
  const stage = page.locator(stageSelector);
  await retry.click();
  await expect(stage).toHaveValue("waiting");
  await stage.selectOption("admitted");
  await retry.click();
  await expect(stage).toHaveValue("waiting");
  expect(
    requests.filter((r) => r.path === progressPath).map((r) => r.method),
  ).toEqual(["GET", "GET", "PUT", "GET"]);
});

test("a delayed progress response cannot restore the private view after logout", async ({
  page,
}) => {
  let release;
  const hold = new Promise((resolve) => (release = resolve));
  const stages = new Map();
  const { saved } = await accountFixture(page, null, { stages, hold });
  stages.set(saved[0], "admitted");
  await restoreSession(page);
  const pending = page.waitForRequest("**" + progressPath);
  await page.locator("#auth-toggle").click();
  const request = await pending;
  await page
    .getByRole("button", { name: "账号设置", exact: true })
    .first()
    .click();
  await page.locator("#auth-logout-button").click();
  await expect(page.locator("#my-account")).toContainText(
    "登录后查看你的个人主页",
  );
  release();
  await (await request.response())?.finished();
  await expect(page.locator("#my-account")).toContainText(
    "登录后查看你的个人主页",
  );
  await expect(page.locator(filterSelector)).toHaveCount(0);
  await expect(page.locator(".account-saved-project")).toHaveCount(0);
});

test("deadline email scope and consent only change after explicit saves", async ({
  page,
}) => {
  const requests = await signedInBoard(page, { scope: "off", language: "zh" });
  expect(requests()).toEqual([]);
  await page.locator("#auth-toggle").click();
  const panel = page.locator("#deadline-reminders");
  const summary = panel.locator("summary");
  await expect(summary).toContainText("关闭");
  await summary.click();
  const scope = panel.locator('[name="scope"]');
  const language = panel.locator('[name="language"]');
  const save = panel.locator("button");
  await expect(language).toBeDisabled();
  await expect(save).toBeDisabled();
  await scope.selectOption("rounds");
  await language.selectOption("en");
  await expect(panel).toContainText("未来 7 天");
  expect(requests().map((r) => r.method)).toEqual(["GET"]);
  await save.click();
  await expect(summary).toContainText("仅单独收藏的轮次");
  await page.setViewportSize({ width: 390, height: 844 });
  await scope.selectOption("all");
  await save.click();
  await expect(summary).toContainText("收藏的轮次和学校");
  expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await page.reload();
  await expect(summary).toContainText("收藏的轮次和学校");
  await summary.click();
  await expect(language).toHaveValue("en");
  await scope.selectOption("off");
  await save.click();
  await expect(summary).toContainText("关闭");
  expect(
    requests().every((r) => r.authorization === "Bearer test-session"),
  ).toBe(true);
  expect(
    requests()
      .filter((r) => r.method === "PUT")
      .map((r) => r.body),
  ).toEqual([
    { scope: "rounds", language: "en", consent: true },
    { scope: "all", language: "en", consent: true },
    { scope: "off", language: "en", consent: false },
  ]);
});

test("a failed reminder request can be retried without changing the saved scope", async ({
  page,
}) => {
  const requests = await signedInBoard(page, {
    scope: "rounds",
    language: "zh",
    fail: new Set(["GET", "PUT"]),
  });
  await page.locator("#auth-toggle").click();
  const panel = page.locator("#deadline-reminders");
  await panel.locator("summary").click();
  await expect(panel).toContainText("暂时无法加载邮件设置");
  await panel.locator("button").click();
  await panel.locator('[name="scope"]').selectOption("off");
  await panel.locator("button").click();
  await expect(panel.getByRole("status")).toContainText("暂时无法确认");
  await expect(panel.locator("summary")).toContainText("仅单独收藏的轮次");
  await panel.locator("button").click();
  await expect(panel.locator("summary")).toContainText("关闭");
  expect(requests().map((r) => r.method)).toEqual(["GET", "GET", "PUT", "PUT"]);
});

test("opening a saved round reads the account without rewriting it", async ({
  page,
}) => {
  const { saved, requests } = await accountFixture(page);
  await page.evaluate(() =>
    localStorage.setItem("gradwindow:authToken", "test-session"),
  );
  const other = await page.context().newPage();
  const url = "/#round-" + saved[0].slice("window:".length);
  await other.goto(url);
  await page.goto("/subjects/");
  await page.goto(url);
  const button = page.locator("#window-detail-header-actions .favorite-button");
  await expect(button).toHaveAttribute("aria-pressed", "true");
  const copy = other.locator("#window-detail-header-actions .favorite-button");
  await expect(copy).toHaveAttribute("aria-pressed", "true");
  expect(requests.map((r) => r.path)).toContain("/me");
  expect(requests.filter((r) => r.path === "/me/favorites")).toEqual([]);
  await button.click();
  await page.close();
  await expect(copy).toHaveAttribute("aria-pressed", "false");
  await expect
    .poll(() =>
      requests
        .filter((r) => r.path === "/me/favorites")
        .map((r) => r.body.favorites),
    )
    .toEqual([[saved[1]]]);
});

test("password login opens personal home, persists removal and clears private view on logout", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const fixture = await accountFixture(page);
  await page.locator("#auth-toggle").click();
  await page.locator("#auth-email").fill("user@example.com");
  await page.locator("#auth-password").fill("my memorable password 123");
  await page.locator("#auth-request-button").click();
  await expect(page.locator("#my-account")).toBeVisible();
  await expect(page.locator("#my-account h1")).toHaveText("我的申请主页");
  await expect
    .poll(() => fixture.requests.some((r) => r.path === reminderPath))
    .toBe(true);
  await expect(page.locator("#deadline-reminders")).toBeHidden();
  // An older account service returns 404. Keep the saved list usable.
  await expect
    .poll(() => fixture.requests.some((r) => r.path === progressPath))
    .toBe(true);
  await expect(page.locator(filterSelector)).toBeHidden();
  await expect(page.locator(stageSelector)).toBeHidden();
  await expect(page.locator(checklist)).toBeHidden();
  await expect(page.locator(".materials-error")).toBeHidden();
  await expect(page.locator(".account-saved-project")).toHaveCount(1);
  await expect(page.locator(".account-saved-school")).toHaveCount(1);
  await page.screenshot({
    path: "test-results/account-desktop.png",
    fullPage: true,
  });
  await expect(page.locator(".account-calendar-grid .account-day")).toHaveCount(
    new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0).getDate(),
  );
  await page.getByRole("button", { name: "下个月", exact: true }).click();
  await page.getByRole("button", { name: "今天", exact: true }).click();
  await page.locator(".account-saved-school button").click();
  await expect(page.locator(".account-saved-school")).toHaveCount(0);
  await expect
    .poll(
      () =>
        fixture.requests.filter((item) => item.path === "/me/favorites").at(-1)
          ?.body.favorites,
    )
    .toEqual([fixture.saved[0]]);
  await page.reload();
  await expect(page.locator(".account-saved-project")).toHaveCount(1);
  await expect(page.locator(".account-saved-school")).toHaveCount(0);
  await page
    .getByRole("button", { name: "账号设置", exact: true })
    .first()
    .click();
  await page.locator("#auth-logout-button").click();
  await page.locator(".auth-card button[data-auth-close]").click();
  await expect(page.locator("#my-account")).toContainText(
    "登录后查看你的个人主页",
  );
  await expect(page.locator(".account-saved-project")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("password reset verifies ownership, and failed sync survives a reload", async ({
  page,
}) => {
  await accountFixture(page);
  await page.locator("#auth-toggle").click();
  await page.locator('[data-auth-mode="reset"]').click();
  await page.locator("#auth-email").fill("user@example.com");
  await page.locator("#auth-password").fill("Abcd12");
  await page.locator("#auth-password-confirm").fill("Abcd12");
  await page.locator("#auth-request-button").click();
  await page.locator("#auth-code").fill("123456");
  await page.locator("#auth-verify-button").click();
  await expect(page.locator("#my-account")).toBeVisible();
  await expect(page.locator("#account-sync-status")).toContainText(
    "收藏会在你的设备之间同步",
  );
  await page.route("https://account.test/me/favorites", (route) =>
    route.fulfill({
      status: 503,
      json: { ok: false },
      headers: { "Access-Control-Allow-Origin": "*" },
    }),
  );
  await page.locator(".account-saved-school button").click();
  await expect(page.locator("#account-sync-status")).toContainText(
    "云端同步失败",
  );
  await page.reload();
  await expect(page.locator(".account-saved-project")).toHaveCount(1);
  await expect(page.locator(".account-saved-school")).toHaveCount(0);
  await expect(page.locator("#account-sync-status")).toContainText(
    "云端同步失败",
  );
});

test("registration checks password confirmation then verifies email, on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const fixture = await accountFixture(page);
  await page.locator('[data-mobile-nav="profile"]').click();
  await page.locator('[data-auth-mode="register"]').click();
  await page.locator("#auth-email").fill("new@example.com");
  await page.locator("#auth-password").fill("Abcd12");
  await page.locator("#auth-password-confirm").fill("Efgh34");
  await page.locator("#auth-request-button").click();
  await expect(page.locator("#auth-status")).toHaveText(
    "两次输入的密码不一致。",
  );
  await page.locator("#auth-password-confirm").fill("Abcd12");
  await page.locator("#auth-request-button").click();
  await expect(page.locator("#auth-verify-form")).toBeVisible();
  await page.locator("#auth-code").fill("123456");
  await page.locator("#auth-verify-button").click();
  await expect(page.locator("#my-account h1")).toHaveText("我的申请主页");
  expect(
    fixture.requests.find((item) => item.path === "/auth/verify").body,
  ).toEqual({
    email: "new@example.com",
    code: "123456",
    password: "Abcd12",
  });
  await expect(page.locator(".account-calendar")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "test-results/account-mobile.png",
    fullPage: true,
  });
  await page.locator('[data-mobile-nav="tracker"]').click();
  await expect(page.locator("#my-account")).toBeHidden();
  await expect(page.locator("#application-board")).toBeVisible();
});

test("personal calendar excludes predicted, unreviewed and other users' records", async ({
  page,
}) => {
  await accountFixture(page);
  const result = await page.evaluate(async () => {
    const { personalEvents } = await import("/account.js");
    const base = {
      universityId: "school-a",
      opensAt: "2026-09-01",
      closesAt: "2026-12-01",
    };
    return personalEvents(
      [
        { ...base, id: "official", dataStatus: "official" },
        { ...base, id: "predicted", dataStatus: "predicted" },
        { ...base, id: "review", trustStatus: "stale" },
        { ...base, id: "other", universityId: "school-b" },
      ],
      new Set(["university:school-a"]),
    ).map((event) => event.record.id);
  });
  expect(result).toEqual(["official", "official"]);
});

test("a seven-day UTC preview uses the last eligible day and deduplicates favorites", async ({
  page,
}) => {
  await accountFixture(page);
  const result = await page.evaluate(async () => {
    const { personalEvents, reminderCount, pendingEvents } =
      await import("/account.js");
    const base = {
      universityId: "a",
      opensAt: "2030-11-12",
      closesAt: "2031-01-01",
      dataStatus: "official",
    };
    const favorites = new Set(["university:a", "window:early"]);
    const events = personalEvents(
      [
        { ...base, id: "early", deadlineSemantics: "before" },
        { ...base, id: "within", closesAt: "2030-12-25" },
        { ...base, id: "outside" },
        {
          ...base,
          id: "not-yet",
          opensAt: "2030-12-25",
          closesAt: "2030-12-26",
        },
        { ...base, id: "today", closesAt: "2030-12-24" },
        { ...base, id: "stale", trustStatus: "stale", closesAt: "2030-12-25" },
        {
          ...base,
          id: "estimate",
          dataStatus: "predicted",
          closesAt: "2030-12-25",
        },
        {
          ...base,
          id: "fixed",
          dataStatus: "recurring",
          closesAt: "2030-12-25",
        },
      ],
      favorites,
    );
    const now = new Date("2030-12-25T07:30:00+08:00");
    const stages = [
      "unmarked",
      "preparing",
      "submitted",
      "waiting",
      "admitted",
      "rejected",
      "withdrawn",
    ];
    const active = stages.map((stage) => {
      const todo = pendingEvents(
        events,
        favorites,
        new Map([["window:early", stage]]),
      );
      return ["rounds", "all"].map((scope) =>
        reminderCount(todo, favorites, scope, now),
      );
    });
    return {
      active,
      last: events.find((e) => e.record.id === "early" && e.type === "deadline")
        .date,
      counts: ["off", "rounds", "all"].map((scope) =>
        reminderCount(events, favorites, scope, now),
      ),
    };
  });
  expect(result).toEqual({
    last: "2030-12-31",
    counts: [0, 1, 2],
    active: [
      [1, 2],
      [1, 2],
      [0, 1],
      [0, 1],
      [0, 1],
      [0, 1],
      [0, 1],
    ],
  });
});
