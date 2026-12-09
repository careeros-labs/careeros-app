import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("h3_ravi_tailors_his_resume_accepts_a_change_and_approves_the_draft", async ({ page }) => {
  await page.goto("/jobs/0193b0a0-0000-7000-8000-00000000a001");
  await page.getByRole("button", { name: "Tailor my resume" }).click();

  const draft = page.getByRole("heading", { name: "Tailored resume draft" });
  await expect(draft).toBeFocused();
  await expect(
    page.getByText("2 suggestions were dropped because your resume did not support them."),
  ).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  const first = page.getByRole("listitem", { name: /^Change 1 of 2/ });
  await first.getByRole("button", { name: "Accept" }).click();
  await expect(first.getByRole("button", { name: "Accept" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByRole("button", { name: "Approve this draft" }).click();
  await expect(page.getByText(/Approved\. Nothing is sent anywhere/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Accept" })).toHaveCount(0);
  await expectNoSeriousAccessibilityProblems(page);
});
