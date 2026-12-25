import { expect, test } from "@playwright/test";

for (const width of [390, 1440]) {
  test(`the three Chinese boards align their search and school rows at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.clock.setFixedTime(new Date("2026-11-20T12:00:00Z"));
    await page.addInitScript(() =>
      localStorage.setItem("gradwindow:language", "zh"),
    );
    let reference;
    for (const path of ["/", "/undergraduate.html", "/business-schools.html"]) {
      await page.goto(path);
      const first = page
        .locator(".application-table .university-group-parent")
        .first();
      const button = first.locator(".university-group-toggle");
      await expect(button).toHaveAttribute("aria-expanded", "false");
      await expect(first).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      const layout = {
        search: await page.locator("#hero-search-form").boundingBox(),
        school: await first.boundingBox(),
      };
      if (path === "/") {
        const timed = page
          .locator(".university-group-parent")
          .filter({ hasText: /UTC[+-]/ })
          .first();
        if (await timed.count()) {
          const deadline = timed.locator("td:nth-child(6)");
          await expect(deadline.locator(".date-primary")).not.toContainText(
            "UTC",
          );
          await expect(deadline.locator(".date-secondary")).toContainText(
            "UTC",
          );
        }
      }
      if (!reference) reference = layout;
      for (const key of ["search", "school"]) {
        for (const dimension of ["x", "y", "width", "height"]) {
          const delta = layout[key][dimension] - reference[key][dimension];
          expect(
            Math.abs(delta),
            `${path} ${key} ${dimension}`,
          ).toBeLessThanOrEqual(4);
        }
      }
      await button.click();
      await expect(button).toHaveAttribute("aria-expanded", "true");
      await expect(
        page.locator(".university-group-child").first(),
      ).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    }
  });
}
