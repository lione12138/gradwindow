import { expect, test } from "@playwright/test";

test("Chinese mobile preview keeps the board in place as the tracker loads", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const html = await (await page.request.get("/")).text();
  const date = html.match(/data-snapshot-date="(\d{4}-\d{2}-\d{2})"/)[1];
  await page.clock.setFixedTime(new Date(date + "T12:00:00"));
  await page.addInitScript(() =>
    localStorage.setItem("gradwindow:language", "zh"),
  );
  await page.route("https://static.cloudflareinsights.com/**", (route) =>
    route.abort(),
  );

  // Hold the module so this checks the HTML snapshot before any translation.
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  await page.route(/\/app\.js(\?.*)?$/, async (route) => {
    await gate;
    await route.continue();
  });
  await page.goto("/", { waitUntil: "commit" });
  const board = page.locator("#application-board");
  const summary = page.locator("#refresh-summary summary");
  const position = () => board.evaluate((el) => el.getBoundingClientRect().top);
  let previewTop;
  try {
    await expect(page.locator(".tracker-preview li").first()).toBeVisible();
    await expect(summary).toHaveText(/每日更新.*(适配器|监控延迟)/, {
      useInnerText: true,
    });
    expect(
      await summary.evaluate((el) => el.scrollWidth <= el.clientWidth),
    ).toBe(true);
    await expect(page.locator('[data-board-mode="school"]')).toHaveText(
      "按学校",
      { useInnerText: true },
    );
    previewTop = await position();
  } finally {
    release();
  }
  await expect(page.locator("#results-school-count")).toHaveAttribute(
    "data-count",
    /\d+/,
  );
  await expect(page.locator(".tracker-preview")).toHaveCount(0);
  expect(Math.abs((await position()) - previewTop)).toBeLessThanOrEqual(1);
});
