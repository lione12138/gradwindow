import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

async function readDirectory() {
  return JSON.parse(await readFile("data/business-schools.json", "utf8"));
}

test("visitors can find Paris-area undergraduate business programmes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/undergraduate.html");
  await page.getByRole("link", { name: "Business schools" }).click();
  await expect(page).toHaveURL(/\/business-schools\.html$/);
  await page.locator("#mobile-filter-toggle").click();
  await page
    .getByRole("combobox", { name: "Region", exact: true })
    .selectOption("paris");
  await page
    .getByRole("combobox", { name: "Degree level", exact: true })
    .selectOption("undergraduate");
  await page.locator("#mobile-filter-apply").click();

  const schools = page.locator(".business-school:visible");
  const parisSchools = (await readDirectory()).filter(
    (school) =>
      school.region === "paris" &&
      school.programmes.some(
        (programme) => programme.level === "undergraduate",
      ),
  );
  await expect(schools.getByRole("heading")).toHaveText(
    parisSchools.map((school) => school.name),
  );
  await expect(
    schools.getByRole("heading", { name: "Audencia Business School" }),
  ).toBeVisible();
  await expect(page.locator(".business-programme-row")).toHaveCount(0);
  await schools.first().locator(".university-group-toggle").click();
  await expect(page.getByText("INSEAD", { exact: true })).not.toBeVisible();
  await expect(
    page.getByRole("link", {
      name: /Bachelor in Data, Society and Organisations/,
    }),
  ).toHaveAttribute(
    "href",
    "https://www.hec.edu/en/bachelor-programs/admissions",
  );

  await page.getByRole("button", { name: "Switch language" }).click();
  await page.getByRole("searchbox").fill("塞尔吉");
  await expect(schools).toHaveCount(1);
  await expect(schools.getByRole("heading")).toHaveText("ESSEC 高等商学院");
  await expect(
    page.getByRole("link", { name: /全球工商管理学士/ }),
  ).toBeVisible();
  await page.getByRole("searchbox").fill("无匹配");
  await expect(page.getByText("没有符合条件的商学院")).toBeVisible();
});

test("business school rows expand by keyboard and preserve their state across views", async ({
  page,
}) => {
  const directory = await readDirectory();
  const entries = directory.flatMap((school) => school.programmes);
  const mbaCount = entries.filter((entry) => entry.level === "mba").length;
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/business-schools.html");
  const schools = page.locator(".business-table .university-group-parent");
  const programmes = page.locator(".business-table .business-programme-row");
  const toggle = schools.first().locator(".university-group-toggle");
  await expect(schools).toHaveCount(directory.length);
  await expect(programmes).toHaveCount(0);
  await toggle.press("Enter");
  await expect(toggle).toBeFocused();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(programmes).toHaveCount(2);
  await page.locator("#business-expand").click();
  await expect(programmes).toHaveCount(entries.length);
  await page.locator("#business-collapse").click();
  await expect(programmes).toHaveCount(0);
  await toggle.click();
  await page.locator('[data-board-mode="degree"]').click();
  await expect(page).toHaveURL(/group=degree/);
  await expect(schools).toHaveCount(0);
  await expect(programmes).toHaveCount(entries.length);
  await expect(page.locator(".business-table")).toHaveCount(3);
  await expect(page.locator("#business-group-actions")).toBeHidden();
  await page.locator('[data-board-mode="school"]').click();
  await expect(programmes).toHaveCount(2);
  await page.goto("/business-schools.html?group=degree");
  await expect(page.locator('[data-board-mode="degree"]')).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.locator('.status-tab[data-level="mba"]').click();
  await expect(programmes).toHaveCount(mbaCount);
  await expect(page.locator(".business-table")).toHaveCount(1);
  await expect(programmes.locator("a.program-link")).toHaveCount(mbaCount);
});

test("a Chinese school search finds POLIMI and links to its official programmes", async ({
  page,
}) => {
  await page.goto("/business-schools.html?group=degree");
  await page.getByRole("searchbox").fill("米兰理工");
  await page.reload();
  await expect(page.getByRole("searchbox")).toHaveValue("米兰理工");
  const links = page.locator(".business-programme-row a.program-link");
  await expect(links.filter({ hasText: "Fintech" })).toHaveAttribute(
    "href",
    "https://www.gsom.polimi.it/en/course/international-master-fintech-finance-digital-innovation",
  );
  await page.locator('.status-tab[data-level="mba"]').click();
  await expect(
    links.filter({ hasText: "International Full-Time MBA" }),
  ).toHaveAttribute(
    "href",
    "https://www.gsom.polimi.it/en/course/international-full-time-mba",
  );
});
