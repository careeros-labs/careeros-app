import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Lina stores her EAD end date only after ticking the box, then deletes it", async ({
  page,
}) => {
  await page.goto("/me/status");
  await expect(
    page.getByText("No dates stored. Add one below if you want a countdown."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const form = page.getByRole("form", { name: "Add a date" });
  const inTwoMonths = new Date(Date.now() + 60 * 86_400_000).toISOString().slice(0, 10);
  await form.getByLabel("End date", { exact: true }).fill(inTwoMonths);
  await form.getByRole("button", { name: "Save date" }).click();
  await expect(form.getByText("Tick the box to store this date.")).toBeVisible();

  await form.getByRole("checkbox").check();
  await form.getByRole("button", { name: "Save date" }).click();
  const card = page.getByRole("article", { name: "EAD ends" });
  await expect(card).toContainText("60 days left");
  await expect(card).toContainText("You can file to renew now.");
  await expectNoSeriousAccessibilityProblems(page);

  const counter = page.getByRole("form", { name: "OPT counter" });
  const startedAgo = new Date(Date.now() - 64 * 86_400_000).toISOString().slice(0, 10);
  await counter.getByLabel("OPT start date").fill(startedAgo);
  await counter.getByRole("checkbox").check();
  await counter.getByRole("button", { name: "Save counter" }).click();
  const days = page.getByRole("article", { name: "Days without a job on OPT" });
  await expect(days).toContainText("Day 65 of 90");
  await expect(days).toContainText("Talk to your DSO now.");
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Delete all my dates" }).click();
  await page.getByRole("button", { name: "Yes, delete all" }).click();
  await expect(
    page.getByText("No dates stored. Add one below if you want a countdown."),
  ).toBeVisible();
});
