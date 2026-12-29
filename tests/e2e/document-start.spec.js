import { expect, test } from "@playwright/test";
import { once } from "node:events";
import { createServer } from "node:http";

const inStyle = (html) => html.indexOf("</style>");

// Fulfilling a route with a prefix ends the document and lets the parser
// synthesize a body. Hold the HTTP response open at the actual parser boundary.
async function withStalledDocument(page, boundary, attempts, run) {
  const html = await (await page.request.get("/")).text();
  const cut = boundary(html);
  expect(cut).toBeGreaterThan(0);
  expect(cut).toBeLessThan(html.length);
  const requests = [];
  let release;
  const server = createServer((request, response) => {
    requests.push(request.url);
    response.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
    });
    if (requests.length > attempts) return response.end(html);
    response.write(html.slice(0, cut));
    release = () => response.end(html.slice(cut));
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  try {
    const origin = `http://127.0.0.1:${server.address().port}`;
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/") return route.continue();
      // All scripts and data come from Playwright's local static server.
      const response = await page.request.get(url.pathname + url.search);
      await route.fulfill({ response });
    });
    await run({ origin, requests, finish: () => release() });
  } finally {
    server.close();
    server.closeAllConnections();
  }
}

test("an unfinished stylesheet retries once, then allows manual recovery at the same URL", async ({
  page,
}) => {
  // Keep native navigation timing. Playwright's simulated clock replaces
  // performance.getEntriesByType and masks the difference between reloads.
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await withStalledDocument(page, inStyle, 2, async ({ origin, requests }) => {
    const url = origin + "/?q=MIT#application-board";
    const started = Date.now();
    await page.goto(url, { waitUntil: "commit" });
    const links = page.locator("#document-links");
    await expect(links.getByRole("link", { name: "申请日历" })).toBeVisible({
      timeout: 4000,
    });
    // A node with a nonempty bounding box can still be invisible to the
    // visitor if the parser never reached the start of the body.
    await expect
      .poll(
        () =>
          page.evaluate(
            () => performance.getEntriesByName("first-contentful-paint").length,
          ),
        { timeout: 2000 },
      )
      .toBe(1);
    await expect(page.locator(".page-shell")).toHaveCount(0);
    await expect.poll(() => requests.length, { timeout: 9000 }).toBe(2);
    expect(Date.now() - started).toBeGreaterThanOrEqual(4900);
    const button = page.locator("#document-retry button");
    await expect(button).toBeVisible({ timeout: 9000 });
    expect(Date.now() - started).toBeGreaterThanOrEqual(9800);
    await expect(button).toHaveAccessibleName(/重试|重新加载|刷新/);
    await expect(page).toHaveURL(url);
    expect(requests).toEqual(["/?q=MIT", "/?q=MIT"]);
    await button.press("Enter");
    await expect(page.locator("#results-school-count")).toHaveAttribute(
      "data-count",
      /[1-9]\d*/,
    );
    await expect(page.locator("#hero-search-input")).toHaveValue("MIT");
    await expect(page).toHaveURL(url);
    await expect(button).toHaveCount(0);
    await expect(links).toHaveCount(0);
    expect(requests).toEqual(["/?q=MIT", "/?q=MIT", "/?q=MIT"]);
  });
});

test("a slow stylesheet offers real routes and never reloads under keyboard focus", async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:theme", "dark"),
  );
  await withStalledDocument(
    page,
    inStyle,
    1,
    async ({ origin, requests, finish }) => {
      await page.goto(origin + "/", { waitUntil: "commit" });
      const links = page.locator("#document-links");
      const calendar = links.getByRole("link", {
        name: "Application calendar",
      });
      await expect(calendar).toBeVisible({ timeout: 4000 });
      await expect(links).toHaveCSS("background-color", "rgb(18, 24, 40)");
      await calendar.focus();
      const paths = await links
        .locator("a")
        .evaluateAll((items) => items.map((a) => new URL(a.href).pathname));
      expect(paths).toEqual([
        "/calendar.html",
        "/undergraduate.html",
        "/business-schools.html",
        "/medical-schools.html",
      ]);
      for (const path of paths)
        expect((await page.request.get(path)).ok()).toBe(true);
      await expect(page.locator("#document-retry button")).toBeVisible({
        timeout: 7000,
      });
      await expect(calendar).toBeFocused();
      expect(requests).toEqual(["/"]);
      finish();
      await expect(links).toHaveCount(0);
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
      );
      expect(requests).toEqual(["/"]);
    },
  );
});

test("an unfinished body preserves early input and dismisses recovery when the stream resumes", async ({
  page,
}) => {
  const afterSearch = (html) =>
    html.indexOf("</form>", html.indexOf('id="hero-search-input"'));
  await withStalledDocument(
    page,
    afterSearch,
    1,
    async ({ origin, requests, finish }) => {
      await page.goto(origin + "/", { waitUntil: "commit" });
      const input = page.locator("#hero-search-input");
      await input.fill("MIT");
      const button = page.locator("#document-retry button");
      await expect(button).toBeVisible({ timeout: 9000 });
      await expect(button).toHaveAccessibleName(/retry|reload|try again/i);
      await expect(input).toBeFocused();
      await expect(page.locator("#document-links")).toHaveCount(0);
      await expect(input).toHaveValue("MIT");
      finish();
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
      );
      await expect(page).toHaveURL(/\?q=MIT$/);
      await expect(input).toHaveValue("MIT");
      await expect(button).toHaveCount(0);
      expect(requests).toEqual(["/"]);
    },
  );
});
