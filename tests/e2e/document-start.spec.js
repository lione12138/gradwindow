import { expect, test } from "@playwright/test";
import { once } from "node:events";
import { createServer } from "node:http";
import { gzipSync } from "node:zlib";

const inStyle = (html) => html.indexOf("</style>");

// Fulfilling a route with a prefix ends the document and lets the parser
// synthesize a body. Hold the HTTP response open at the actual parser boundary.
async function withStalledDocument(page, boundary, attempts, run) {
  const html = await (await page.request.get("/")).text();
  const cut = boundary(html);
  expect(cut).toBeGreaterThan(0);
  expect(cut).toBeLessThan(html.length);
  const requests = [];
  const pending = [];
  const server = createServer(async (request, response) => {
    // Routing in Playwright disables the HTTP cache. Use the browser's real
    // cache so we test how many times the replacement HTML crosses the wire.
    if (request.url.split("?")[0] !== "/") {
      const resource = await page.request.get(request.url);
      response.writeHead(resource.status(), {
        "Content-Type": resource.headers()["content-type"],
      });
      return response.end(await resource.body());
    }
    requests.push(request.url);
    response.writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=600",
    });
    if (requests.length > attempts) return response.end(html);
    response.write(html.slice(0, cut));
    pending.push(response);
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  try {
    const origin = `http://127.0.0.1:${server.address().port}`;
    await run({
      origin,
      requests,
      finish: (index = 0) => pending[index].end(html.slice(cut)),
      truncate: (index = 0, tail = "") => pending[index].end(tail),
      aborted: (index) => pending[index].destroyed,
    });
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
  await withStalledDocument(
    page,
    inStyle,
    2,
    async ({ origin, requests, aborted }) => {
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
              () =>
                performance.getEntriesByName("first-contentful-paint").length,
            ),
          { timeout: 2000 },
        )
        .toBe(1);
      await expect(page.locator(".page-shell")).toHaveCount(0);
      await expect.poll(() => requests.length, { timeout: 9000 }).toBe(2);
      expect(Date.now() - started).toBeGreaterThanOrEqual(4900);
      const button = page.locator("#document-retry button");
      await expect(button).toBeVisible({ timeout: 9000 });
      await expect.poll(() => aborted(1), { timeout: 7500 }).toBe(true);
      expect(Date.now() - started).toBeGreaterThanOrEqual(9800);
      await expect(button).toHaveAccessibleName(/重试|重新加载|刷新/);
      await expect(page).toHaveURL(url);
      expect(requests).toEqual(["/?q=MIT", "/?__gw_retry=1&q=MIT"]);
      await button.press("Enter");
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
      );
      await expect(page.locator("#hero-search-input")).toHaveValue("MIT");
      await expect(page).toHaveURL(url);
      await expect(button).toHaveCount(0);
      await expect(links).toHaveCount(0);
      expect(requests).toEqual(["/?q=MIT", "/?__gw_retry=1&q=MIT", "/?q=MIT"]);
    },
  );
});

test("the recovery code and a paintable body arrive before large routing and style blocks", async ({
  request,
}) => {
  const html = await (await request.get("/")).text();
  const monitor = html.indexOf("</script>") + 9;
  const body = html.indexOf("<body>");
  expect(html.slice(0, monitor)).toContain("document-retry");
  expect(body).toBeGreaterThan(monitor);
  expect(gzipSync(html.slice(0, monitor)).length).toBeLessThan(1550);
  expect(gzipSync(html.slice(0, body + 6)).length).toBeLessThan(3400);
  expect(body).toBeLessThan(html.indexOf("gradwindowSearchPart"));
});

test("early EOF recovers once from a complete copy, preserving search, anchor and history", async ({
  page,
}) => {
  const early = (html) => html.indexOf("</script>") + 9;
  await withStalledDocument(
    page,
    early,
    1,
    async ({ origin, requests, truncate }) => {
      const url = origin + "/?q=MIT#application-board";
      await page.goto(url, { waitUntil: "commit" });
      const length = await page.evaluate(() => history.length);
      truncate();
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
        { timeout: 8000 },
      );
      await expect(page.locator("#hero-search-input")).toHaveValue("MIT");
      await expect(page).toHaveURL(url);
      expect(await page.evaluate(() => history.length)).toBe(length);
      expect(requests).toEqual(["/?q=MIT", "/?__gw_retry=1&q=MIT"]);
    },
  );
});

test("a stalled backup cannot interrupt the original as it completes", async ({
  page,
}) => {
  await withStalledDocument(
    page,
    inStyle,
    2,
    async ({ origin, requests, finish, aborted }) => {
      await page.goto(origin + "/", { waitUntil: "commit" });
      await expect.poll(() => requests.length, { timeout: 7500 }).toBe(2);
      finish();
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
      );
      await expect.poll(() => aborted(1)).toBe(true);
      await expect(page.locator("#document-retry")).toHaveCount(0);
      expect(requests).toEqual(["/", "/?__gw_retry=1"]);
    },
  );
});

test("a partial copy cannot replace a truncated document", async ({ page }) => {
  await withStalledDocument(
    page,
    inStyle,
    2,
    async ({ origin, requests, truncate }) => {
      await page.goto(origin + "/", { waitUntil: "commit" });
      const complete = page.waitForEvent("requestfinished", (r) =>
        r.url().includes("__gw_retry"),
      );
      truncate();
      await expect.poll(() => requests.length).toBe(2);
      truncate(1, "</style></body></html>");
      await complete;
      await expect(page.locator("#document-retry button")).toBeVisible();
      await expect(page.locator("#document-links")).toBeVisible();
      expect(requests).toEqual(["/", "/?__gw_retry=1"]);
    },
  );
});

test("two requests stuck before the body still paint a usable manual retry", async ({
  page,
}) => {
  const beforeBody = (html) => html.indexOf("</script>") + 9;
  await withStalledDocument(
    page,
    beforeBody,
    2,
    async ({ origin, requests }) => {
      await page.goto(origin + "/", { waitUntil: "commit" });
      await expect
        .poll(
          () =>
            page.evaluate(
              () =>
                performance.getEntriesByName("first-contentful-paint").length,
            ),
          { timeout: 13500 },
        )
        .toBe(1);
      expect(requests).toEqual(["/", "/?__gw_retry=1"]);
      const button = page.locator("#document-retry button");
      await expect(button).toBeVisible();
      await button.click();
      await expect(page.locator("#results-school-count")).toHaveAttribute(
        "data-count",
        /[1-9]\d*/,
      );
      expect(requests).toEqual(["/", "/?__gw_retry=1", "/"]);
    },
  );
});

test("a replacement page cannot start another automatic recovery", async ({
  page,
}) => {
  await withStalledDocument(
    page,
    inStyle,
    1,
    async ({ origin, requests, truncate }) => {
      await page.goto(
        origin + "/?__gw_retry=1&q=Computer+Science#application-board",
        { waitUntil: "commit" },
      );
      truncate();
      await expect(page).toHaveURL(
        origin + "/?q=Computer+Science#application-board",
      );
      await expect(page.locator("#document-retry button")).toBeVisible();
      await expect(page.locator("#document-links")).toBeVisible();
      expect(requests).toEqual(["/?__gw_retry=1&q=Computer+Science"]);
    },
  );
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
