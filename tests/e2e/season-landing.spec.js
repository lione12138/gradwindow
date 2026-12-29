import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 } });

for (const path of ["/intake/2027-fall/", "/opening/2026-12/"]) {
  test.describe(path, () => {
    test.beforeEach(async ({ page }) => {
      await page.goto(path);
      await expect(page.locator(".landing-card h3 a").first()).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(390);
    });

    test("university search filters locally and restores every group", async ({
      page,
    }) => {
      const form = page.locator("form.season-search");
      const search = form.locator('input[type="search"]');
      const output = form.locator("output");
      const cards = page.locator(".landing-card:visible h3 a");
      const groups = page.locator("section[data-season]:visible");
      const names = await cards.allTextContents();
      const total = new RegExp(`\\b${names.length}\\b`);
      const groupCount = await groups.count();
      await expect(output).toContainText(total);
      const requests = [];
      page.on("request", (request) => {
        if (["fetch", "xhr", "document"].includes(request.resourceType()))
          requests.push(request.url());
      });

      const longest = names.reduce((a, b) => (a.length > b.length ? a : b));
      await search.fill(longest.toLowerCase());
      await expect(cards).toHaveText([longest]);
      await expect(groups).toHaveCount(1);
      await expect(output).toContainText(/\b1\b/);

      for (const [query, country] of [
        ["UK", "United Kingdom"],
        ["USA", "United States"],
      ]) {
        await search.fill(query);
        const countries = page.locator(".school-country");
        const expected = (await countries.allTextContents()).filter(
          (c) => c === country,
        );
        await expect(cards).toHaveCount(expected.length);
        await expect(page.locator(".school-country:visible")).toHaveText(
          expected,
        );
      }

      await search.fill("zzznomatchzzz");
      await expect(cards).toHaveCount(0);
      await expect(groups).toHaveCount(0);
      await expect(output).toContainText("No matching");

      await form.locator('button[type="reset"]').click();
      await expect(search).toHaveValue("");
      await expect(cards).toHaveText(names);
      await expect(groups).toHaveCount(groupCount);
      await expect(output).toContainText(total);
      expect(requests).toEqual([]);
    });

    test.describe("without JavaScript", () => {
      test.use({ javaScriptEnabled: false });

      test("schools and active example rounds remain navigable", async ({
        page,
      }) => {
        await expect(page.locator("form.season-search")).toBeHidden();
        const cards = page.locator("section[data-season] .landing-card");
        const count = await page.locator(".landing-card").count();
        const links = cards.locator('h3 a[href*="/university/"]:visible');
        await expect(links).toHaveCount(count);

        const active = page.locator(
          'section:is([data-season="open"], [data-season="later"]) .landing-card',
        );
        if (!(await active.count())) return;
        const examples = active.locator('.season-example a[href*="#window-"]');
        await expect(examples).toHaveCount(await active.count());
        const first = examples.first();
        const url = await first.evaluate((link) => link.href);
        const school = await active
          .first()
          .locator("h3 a")
          .evaluate((link) => link.href);
        expect(url.split("#")[0]).toBe(school);
        await first.click();
        await expect(page).toHaveURL(url);
        await expect(page.locator("li:target")).toBeInViewport();
        await page.goBack();
        await expect(page).toHaveURL(path);
        await expect(links).toHaveCount(count);
      });
    });
  });
}
