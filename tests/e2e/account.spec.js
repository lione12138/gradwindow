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

async function accountFixture(page, reminders) {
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
  const board = page.waitForResponse("**/data/frontend-start*.json");
  await page.goto("/");
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
  const { records, universities } = unpackTrackerIndex(
    await (await board).json(),
  ).index;
  const record = decodeRecordBundle(records, universities).find(
    (item) => item.dataStatus === "official" && item.trustStatus === "current",
  );
  const saved = [`window:${record.id}`, `university:${record.universityId}`];
  favorites = saved;
  return { requests, saved };
}

async function signedInBoard(page, settings) {
  const { requests } = await accountFixture(page, settings);
  await page.evaluate(() =>
    localStorage.setItem("gradwindow:authToken", "test-session"),
  );
  await page.reload();
  await expect(page.locator("#auth-toggle")).toHaveText("个人主页");
  return () => requests.filter((request) => request.path === reminderPath);
}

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
    const { personalEvents, reminderCount } = await import("/account.js");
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
    return {
      last: events.find((e) => e.record.id === "early" && e.type === "deadline")
        .date,
      counts: ["off", "rounds", "all"].map((scope) =>
        reminderCount(events, favorites, scope, now),
      ),
    };
  });
  expect(result).toEqual({ last: "2030-12-31", counts: [0, 1, 2] });
});
