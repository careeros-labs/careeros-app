import { expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ctrl+J opens the assistant, which answers and shows the tool it used", async ({ page }) => {
  await page.goto("/");
  // The shell listens for the key only after it has drawn, so wait for the Ask button first.
  await expect(page.getByRole("button", { name: /Ask/ })).toBeVisible();
  await page.keyboard.press("Control+j");
  const assistant = page.getByRole("dialog", { name: "CareerOS Assistant" });
  await expect(assistant).toBeVisible();
  await assistant.getByLabel("Ask CareerOS").fill("show C2C Spark jobs over $75");
  await assistant.getByRole("button", { name: "Ask" }).click();
  await expect(assistant.getByText("One job fits")).toBeVisible();
  await expect(assistant.getByText("search_jobs")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(assistant).toBeHidden();
});
