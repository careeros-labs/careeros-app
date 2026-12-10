import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(async ({ page }) => {
  await skipWelcome(page);
  await page.addInitScript(() => localStorage.setItem("careeros.mock.admin", "1"));
});

test("Lina from the team adds a board, checks one now, pauses one and reads system health", async ({
  page,
}) => {
  await page.goto("/settings");
  const sources = page.getByRole("region", { name: "Job sources" });
  await expect(sources.getByText("3 boards: 1 OK, 1 failing, 1 paused.")).toBeVisible();

  const form = sources.getByRole("form", { name: "Add a job board" });
  await form.getByLabel("Company").fill("Sam Labs");
  await form.getByLabel("Board link").fill("https://jobs.lever.co/samlabs");
  await form.getByLabel("How often").selectOption("hot");
  await form.getByRole("button", { name: "Add board" }).click();
  await expect(form.getByText("Sam Labs (lever) is in the list.")).toBeVisible();
  await expect(sources.getByText("4 boards: 2 OK, 1 failing, 1 paused.")).toBeVisible();

  await sources.getByText("Show every board").click();
  await sources.getByRole("button", { name: "Check now for Example Bank" }).click();
  await expect(sources.getByText("Read finished: 12 jobs.")).toBeVisible();
  await sources.getByRole("button", { name: "Pause Acme Analytics" }).click();
  await expect(sources.getByRole("button", { name: "Resume Acme Analytics" })).toBeVisible();

  const health = page.getByRole("region", { name: "System health" });
  await expect(health.getByText(/^Running/)).toBeVisible();
  await expect(health.getByText(/It may have stopped/)).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});
