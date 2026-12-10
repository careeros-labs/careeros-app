import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi sets a weekly target, plans his day, snoozes the profile reminder and copies his week", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await page.getByText("Plan your week").click(); // the plan is folded on Today
  const plan = page.getByRole("region", { name: "Your plan" });
  await expect(plan.getByText("1 application sent this week. No weekly target yet.")).toBeVisible();
  await expect(plan.getByText(/Silence and rejections are normal/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await plan.getByLabel("Applications this week").fill("10");
  await plan.getByLabel("Time per day").selectOption("60");
  await plan.getByRole("button", { name: "Save plan" }).click();
  await expect(plan.getByText("1 of 10 applications sent this week.")).toBeVisible();
  await expect(plan.getByRole("heading", { name: "Today: 60 minutes" })).toBeVisible();

  await plan.getByLabel("New task").fill("Tailor the Example Bank resume");
  await plan.getByRole("button", { name: "Add task" }).click();
  const task = plan.getByRole("checkbox", { name: "Tailor the Example Bank resume" });
  await task.click(); // saved first, then shown ticked
  await expect(task).toBeChecked();
  await expect(
    plan.getByText("Today: 1 of 1 planned task done and 1 application sent."),
  ).toBeVisible();

  await plan
    .getByRole("region", { name: "Be findable" })
    .getByRole("button", { name: "Remind me in 7 days" })
    .click();
  await expect(plan.getByRole("region", { name: "Be findable" })).toHaveCount(0);

  await plan.getByRole("button", { name: "Copy summary" }).click();
  await expect(plan.getByText("Copied. Paste it in a message to a friend.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("My job search");
  await expectNoSeriousAccessibilityProblems(page);
});
