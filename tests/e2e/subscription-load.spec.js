import { expect, test } from "@playwright/test";

const verificationScript = "script[data-gradwindow-turnstile]";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "GRADWINDOW_CONFIG", {
      get: () => ({ subscribeUrl: location.origin, turnstileSiteKey: "test" }),
      set: () => {},
    });
  });
  await page.route("https://challenges.cloudflare.com/**", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `window.turnstile = {
        render(element, {action}) {
          element.append(document.createTextNode(action));
          return element.id;
        },
        getResponse() { return window.testResponse || ""; },
        reset() { window.testResponse = ""; }
      };`,
    }),
  );
});

test("alerts wait for the disclosure and require a verified response", async ({
  page,
}) => {
  const posts = [];
  await page.route("**/subscribe", (route) => {
    posts.push(route.request().postDataJSON());
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto("/?subscription=confirmed");
  const status = page.locator("#subscribe-status");
  await expect(status).toContainText("Subscription confirmed");
  await page.locator("#language-toggle").click();
  await expect(status).toContainText("订阅确认成功");
  await expect(page.locator(verificationScript)).toHaveCount(0);
  const toggle = page.locator(".subscribe-disclosure summary");
  await toggle.click();
  const widget = page.locator("#turnstile-container");
  await expect(widget).toHaveText("turnstile-spin-v1");
  await toggle.click();
  await toggle.click();
  await page.locator("#subscribe-email").fill("reader@example.test");
  await page.locator("#subscribe-consent").check();
  await page.locator("#subscribe-button").click();
  await expect(status).toHaveClass(/error/);
  expect(posts).toHaveLength(0);
  await page.evaluate(() => {
    window.testResponse = "test-challenge";
  });
  await page.locator("#subscribe-button").click();
  await expect(status).toHaveClass(/success/);
  expect(posts).toEqual([
    {
      email: "reader@example.test",
      language: "zh",
      consent: true,
      turnstileToken: "test-challenge",
    },
  ]);
  await expect(widget).toHaveText("turnstile-spin-v1");
});

test("alerts opened before startup and sign-in share one script", async ({
  page,
}) => {
  let resume;
  const pause = new Promise((resolve) => (resume = resolve));
  await page.route("**/app.js*", async (route) => {
    await pause;
    await route.continue();
  });
  await page.goto("/", { waitUntil: "commit" });
  await page.locator(".subscribe-disclosure summary").click();
  await expect(page.locator("#subscribe-email")).toBeVisible();
  resume();
  await expect(page.locator("#turnstile-container")).toHaveText(
    "turnstile-spin-v1",
  );
  await page.locator("#auth-toggle").click();
  await expect(page.locator("#auth-turnstile")).toHaveText("auth-login");
  await expect(page.locator(verificationScript)).toHaveCount(1);
});
