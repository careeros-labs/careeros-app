import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";

test("a new user is sent to the welcome steps once and ends with first matches", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page).toHaveURL("/welcome");
  await expect(page.getByText("Step 1 of 6")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: /I look for contracts/ }).click();
  await page.getByRole("textbox", { name: "Add a job title" }).fill("Data Engineer");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("radio", { name: "Remote preferred" }).check();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("Step 4 of 6")).toBeVisible();
  await page.getByRole("textbox", { name: "C2C lowest pay" }).fill("65");
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Next" }).click();

  await expect(page.getByText("Step 5 of 6")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
  await page.getByRole("button", { name: "Save and see my matches" }).click();
  await expect(page.getByText("Step 6 of 6")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Your first matches" }).getByRole("article"),
  ).toHaveCount(3);
  await expectNoSeriousAccessibilityProblems(page);

  // Back on Today the welcome steps are not offered again.
  await page.getByRole("link", { name: "Go to Today" }).click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { level: 1, name: "Today" })).toBeVisible();
});
