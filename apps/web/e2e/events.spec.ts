import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi opens the events radar from Network and adds a job fair", async ({ page }) => {
  await page.goto("/network");
  await page.getByRole("link", { name: "Events radar" }).click();
  const list = page.getByRole("list", { name: "Coming up" });
  await expect(list).toContainText("Hiring event: Senior Data Engineer");
  await expect(list).toContainText("Job post: Senior Data Engineer");
  await expectNoSeriousAccessibilityProblems(page);

  const form = page.getByRole("form", { name: "Add an event" });
  await form.getByLabel("Name").fill("City tech job fair");
  await form.getByLabel("Day").fill("2027-01-14");
  await form.getByLabel("Place").fill("Convention center");
  await form.getByRole("button", { name: "Add event" }).click();
  await expect(list).toContainText("City tech job fair");
  await expect(list).toContainText("Thu, Jan 14, 2027 · Convention center");
  await expectNoSeriousAccessibilityProblems(page);
});
