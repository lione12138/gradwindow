import { expect, test } from "@playwright/test";

test.use({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } });

test("archive links land directly on a sourced deadline without scripts", async ({
  page,
}) => {
  await page.goto("/deadline/2026-02/");
  await expect(page.locator("html")).toHaveCSS("scroll-behavior", "auto");
  const links = page.locator('a[href$="#next-deadline"]');
  // A snapshot may have no remaining official or mapped policy deadlines.
  if (!(await links.count())) {
    await expect(page.locator("#next-deadline")).toHaveCount(0);
    return;
  }
  await links.first().click();
  await expect(page).toHaveURL(/\/deadline\/\d{4}-\d{2}\/#next-deadline$/);
  const row = page.locator(".month-deadlines li:target");
  await expect(row).toBeInViewport();
  await expect(row.locator("strong").first()).toContainText(
    /Verified official deadline|Official recurring policy/,
  );
  await expect(row.locator('a[href*="#window-"]')).toHaveCount(1);
});
