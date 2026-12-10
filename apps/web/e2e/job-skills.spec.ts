import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi sees which skills a job asks for and marks one he has", async ({ page }) => {
  // The first save of preferences makes Ravi's profile.
  await page.goto("/me");
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await page.getByRole("combobox", { name: "C2C pay per" }).selectOption("hour");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
  await page.getByRole("button", { name: "Cards" }).click();
  await page.getByRole("link", { name: "Details for Senior Data Engineer" }).click();
  // The job opens beside the list; skills are under its Requirements tab.
  await page.getByRole("tab", { name: "Requirements" }).click();
  const skills = page.getByRole("region", { name: "Skills" });
  await expect(skills.getByText("You match 1 of 2 required skills.")).toBeVisible();
  await expect(skills.getByText("From the posting: “Build data pipelines").first()).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await skills.getByRole("button", { name: "I have this: Spark" }).click();
  await expect(skills.getByText("Added Spark to your skills.")).toBeVisible();
  await expect(skills.getByText("You match 2 of 2 required skills.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
