import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi passes on a job, undoes it, passes again and brings it back from Passed jobs", async ({
  page,
}) => {
  const title = "Java Backend Developer";
  await page.goto("/jobs");
  await expect(page.getByText("About 4 jobs")).toBeVisible();

  await page.getByRole("button", { name: `Pass ${title}` }).click();
  const why = page.getByRole("group", { name: `Why is ${title} not for you?` });
  await expect(why.getByRole("button", { name: "Not my field" })).toBeFocused();
  await expectNoSeriousAccessibilityProblems(page);
  await why.getByRole("button", { name: "Too junior" }).click();
  await expect(page.getByText("Passed · Too junior")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: `Undo pass on ${title}` }).click();
  await expect(page.getByRole("button", { name: `Pass ${title}` })).toBeVisible();

  // Keyboard only this time: Enter opens the picker, Tab moves to "Too senior".
  await page.getByRole("button", { name: `Pass ${title}` }).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Passed · Too senior")).toBeVisible();
  // After the 10 seconds for Undo, the list drops the job.
  await expect(page.getByText("About 3 jobs")).toBeVisible({ timeout: 15_000 });

  // The mock keeps passes in page memory, so the rest moves by links, never a reload.
  await page.getByText("More ▾").click();
  await page.getByRole("link", { name: "Passed jobs" }).click();
  await expect(page).toHaveURL("/jobs/passed");
  const passed = page.getByRole("list", { name: "Passed jobs" });
  await expect(passed).toContainText(title);
  await expectNoSeriousAccessibilityProblems(page);
  await passed.getByRole("button", { name: `Undo pass on ${title}` }).click();
  await expect(page.getByText(/You have not passed on any job/)).toBeVisible();

  await page.getByRole("link", { name: "Back to jobs" }).click();
  await expect(page.getByText("About 4 jobs")).toBeVisible();
});
