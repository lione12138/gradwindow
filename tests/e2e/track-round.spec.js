import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

async function favorites(page) {
  return page.evaluate(() =>
    JSON.parse(localStorage.getItem("gradwindow:favorites") || "[]"),
  );
}

async function openRound(page, fromSchool) {
  await page.goto("/subjects/");
  const topics = page.locator(".landing-card h3 a");
  test.skip(!(await topics.count()), "No active subject comparisons");
  await topics.first().click();
  let row = page.locator('[data-rounds] li[id^="round-"]').first();
  const id = (await row.getAttribute("id")).slice("round-".length);
  if (fromSchool) {
    await row.locator(".subject-programme a").click();
    row = page.locator('[data-windows="official"] li:target');
    await expect(row).toHaveAttribute("id", `window-${id}`);
  }

  const link = row.locator("a.track-round");
  await expect(link).toHaveAttribute("href", `../../#round-${id}`);
  await expect(link).toHaveAttribute("target", "_blank");
  const requests = [];
  const heavy =
    /^\/data\/(frontend-closed|programme-search|reviewed-deadlines)\.json$/;
  page.context().on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (heavy.test(pathname)) requests.push(pathname);
  });
  const opened = page.context().waitForEvent("page");
  await link.click();
  const board = await opened;
  await expect(board).toHaveURL(`/#round-${id}`);
  await expect(board.locator("#window-detail-panel")).toBeVisible();
  const actions = board.locator("#window-detail-header-actions");
  await expect(actions.locator(".calendar-menu-trigger")).toBeVisible();
  const button = actions.locator(".favorite-button");
  await expect(button).toHaveAttribute("data-favorite-key", `window:${id}`);
  await expect(button).toHaveAttribute("aria-pressed", "false");
  expect(await favorites(board)).toEqual([]);
  expect(requests).toEqual([]);
  return { board, button, id };
}

test("subject links let the visitor save only the chosen round", async ({
  page,
}) => {
  const { board, button, id } = await openRound(page, false);
  const menu = board.locator("#window-detail-header-actions .calendar-menu");
  await menu.locator("summary").click();
  const downloaded = board.waitForEvent("download");
  await menu.locator("button").last().click();
  const body = await readFile(await (await downloaded).path(), "utf8");
  expect(body.match(/BEGIN:VEVENT/g)).toHaveLength(1);
  expect(body).toContain(`UID:${id}@gradwindow`);
  const applicant = await board
    .locator(".window-detail-field strong")
    .nth(2)
    .innerText();
  expect(body).toContain(applicant.replaceAll(",", "\\,"));
  expect(await favorites(board)).toEqual([]);
  await button.click();
  expect(await favorites(board)).toEqual([`window:${id}`]);
  await board.reload();
  await expect(board.locator("#window-detail-panel")).toBeVisible();
  await expect(button).toHaveAttribute("aria-pressed", "true");
  await board.keyboard.press("Escape");
  await expect(board.locator("#window-detail-panel")).toBeHidden();
  await expect(board).toHaveURL("/");
});

test("two detail tabs keep independent selections and reflect removals", async ({
  page,
}) => {
  const { board, button, id } = await openRound(page, false);
  const otherLink = page.locator(".track-round").nth(1);
  const opened = page.context().waitForEvent("page");
  await otherLink.click();
  const other = await opened;
  const second = other.locator(
    "#window-detail-header-actions .favorite-button",
  );
  await expect(second).toHaveAttribute("aria-pressed", "false");
  const key = await second.getAttribute("data-favorite-key");
  expect(key).not.toBe(`window:${id}`);
  await button.click();
  await expect(other.locator("#favorite-count")).toHaveText("1");
  await second.click();
  await expect(board.locator("#favorite-count")).toHaveText("2");
  expect(await favorites(board)).toEqual([`window:${id}`, key]);
  await button.click();
  await expect(other.locator("#favorite-count")).toHaveText("1");
  expect(await favorites(other)).toEqual([key]);
});

test.describe("mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test("a school round opens the same detail and closes cleanly", async ({
    page,
  }) => {
    const { board, button } = await openRound(page, true);
    await button.click();
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await board
      .locator(".window-detail-header [data-window-detail-close]")
      .click();
    await expect(board.locator("#window-detail-panel")).toBeHidden();
    await expect(board).toHaveURL("/");
  });
});

test("an unknown round reports the problem without saving anything", async ({
  page,
}) => {
  await page.goto("/#round-fake-round");
  await expect(page.locator("#tracker-load-error")).toBeVisible();
  await expect(page.locator("#tracker-load-error")).not.toBeEmpty();
  await expect(page.locator("#window-detail-panel")).toBeHidden();
  expect(await favorites(page)).toEqual([]);
});
