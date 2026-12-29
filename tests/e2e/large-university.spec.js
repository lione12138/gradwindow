import { expect, test } from "@playwright/test";

const school = "/university/university-of-glasgow/";
const groups = "[data-windows] > ul > li";

test.describe("mobile without JavaScript", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } });

  test("a fresh visit lands on a deep round in the full list", async ({
    page,
  }) => {
    await page.goto(school);
    const id = await page
      .locator(".window-rounds > li")
      .last()
      .getAttribute("id");
    // Force a fresh document so fragment navigation runs on initial layout.
    await page.goto("about:blank");
    await page.goto(school + "#" + id);
    await expect(page.locator("li:target")).toBeInViewport();
    await expect(page.locator(groups + ":has(:target)")).toHaveCSS(
      "content-visibility",
      "visible",
    );
  });
});

test("tabbing into a deferred group and printing reveal its contents", async ({
  page,
}) => {
  await page.goto(school);
  const list = page.locator("[data-windows] > ul").first();
  const items = list.locator(":scope > li");
  const group = items.nth(49);
  await expect(group).toHaveCSS("content-visibility", "auto");
  await items.nth(48).locator("a").last().focus();
  await page.keyboard.press("Tab");
  await expect(group.locator("a").first()).toBeFocused();
  await expect(group).toHaveCSS("content-visibility", "visible");
  await expect(items.last()).toHaveCSS("content-visibility", "auto");
  await page.emulateMedia({ media: "print" });
  await expect(items.last()).toHaveCSS("content-visibility", "visible");
});

test("changing status while a programme is hidden restores the right rounds", async ({
  page,
}) => {
  await page.goto(school);
  const lists = page.locator(".window-rounds");
  // Prefer mixed rounds, even as the application cycle changes.
  const index = await lists.evaluateAll((nodes) =>
    nodes.findIndex((list) => {
      const statuses = Array.from(list.children, (row) => row.dataset.status);
      return new Set(statuses).size > 1;
    }),
  );
  const rows = lists.nth(Math.max(index, 0)).locator(":scope > li");
  const statuses = await rows.evaluateAll((nodes) =>
    nodes.map((row) => row.dataset.status),
  );
  const visible = () =>
    rows.evaluateAll((nodes) => nodes.map((row) => !row.closest("[hidden]")));
  const filter = page.locator("#filter-window-status");
  const search = page.locator("#find-window");
  await filter.selectOption(statuses[0]);
  await search.fill("zzznomatchzzz");
  await expect.poll(visible).toEqual(statuses.map(() => false));
  const next = statuses.find((s) => s !== statuses[0]) || "";
  await filter.selectOption(next);
  await search.clear();
  await expect.poll(visible).toEqual(statuses.map((s) => !next || s === next));
  await page.locator('.window-finder button[type="reset"]').click();
  await expect.poll(visible).toEqual(statuses.map(() => true));
});
