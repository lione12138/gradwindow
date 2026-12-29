import { expect, test } from "@playwright/test";
import { join } from "node:path";

const site = process.env.GW_TEST_SITE || "site";
const beacon = "https://static.cloudflareinsights.com/beacon.min.js";

async function checkAnalytics(page, urls, expectedRequests) {
  let requests = 0;
  // Only the built HTML and a local beacon stub may load, even on the live hostname.
  await page.route("**/*", (route) => {
    const request = route.request();
    if (request.url() === beacon) {
      requests++;
      return route.fulfill({
        contentType: "application/javascript",
        body: "window.beaconConfig = JSON.parse(document.currentScript.dataset.cfBeacon);",
      });
    }
    if (request.isNavigationRequest() && request.frame() === page.mainFrame()) {
      const path = new URL(request.url()).pathname.slice(1);
      const file = !path || path.endsWith("/") ? path + "index.html" : path;
      return route.fulfill({ path: join(site, file) });
    }
    return route.abort();
  });

  for (const url of urls) {
    // Each URL is a fresh entry, even when only its fragment changes.
    await page.goto("about:blank");
    requests = 0;
    await page.goto(url);
    expect(requests, url).toBe(expectedRequests);
    if (expectedRequests) {
      const config = await page.evaluate(() => window.beaconConfig);
      expect(config, url).toMatchObject({
        token: expect.stringMatching(/^[0-9a-f]{32}$/),
        spa: false,
      });
    }
  }
}

test("public production pages load one configured analytics script", async ({
  page,
}) => {
  await checkAnalytics(
    page,
    [
      "https://gradwindow.com/",
      "https://gradwindow.com/?utm_source=google",
      "https://gradwindow.com/calendar.html",
      "https://gradwindow.com/deadline/2026-02/#next-deadline",
      "https://gradwindow.com/university/university-of-cambridge/#window-example",
      "https://gradwindow.com/?university=example&group=deadline",
      "https://gradwindow.com/subjects/#round-example",
      "https://gradwindow.com/subjects/#area-computing",
    ],
    1,
  );
  await page.goto("https://gradwindow.com/subjects/#area-business");
  await expect(page.locator(`script[src="${beacon}"]`)).toHaveCount(1);
});

test("local, preview, admin and credential URLs never request analytics", async ({
  page,
}) => {
  await checkAnalytics(
    page,
    [
      "http://127.0.0.1:4173/",
      "http://localhost:4173/calendar.html",
      "https://preview.workers.dev/university/university-of-cambridge/",
      "https://gradwindow.com/admin.html",
      "https://gradwindow.com/?token=secret",
      "https://gradwindow.com/#access_token=secret",
      "https://gradwindow.com/?subscription=confirmed",
      "https://gradwindow.com/#my-account",
      "https://gradwindow.com/?q=private",
      "https://gradwindow.com/?utm_source=user%40example.org",
    ],
    0,
  );
});
