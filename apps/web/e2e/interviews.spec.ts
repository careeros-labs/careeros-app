import { readFile } from "node:fs/promises";

import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// Tomorrow at 10:00 on this computer, as a datetime-local box wants it; the browser shares the zone.
function tomorrowAtTen() {
  const day = new Date(Date.now() + 86_400_000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}T10:00`;
}

test("Ravi adds an interview round, sees it under Interviews and on Today, and saves the .ics", async ({
  page,
}) => {
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  await page.getByRole("link", { name: "Open in Applications" }).click();
  await expect(page).toHaveURL(/\/applications/); // Jobs has its own Table button
  await page.getByRole("button", { name: "Table" }).click(); // rounds, history and bulk live in the table

  await page.getByRole("button", { name: "Rounds for Senior Data Engineer" }).click();
  const panel = page.getByRole("region", { name: "Rounds for Senior Data Engineer" });
  await expect(panel.getByText("No rounds yet.")).toBeVisible();
  await panel.getByRole("button", { name: "Add a round" }).click();
  const form = panel.getByRole("form", { name: "New round" });
  await form.getByLabel("Round type").selectOption("client_technical");
  await form.getByLabel("Format").selectOption("video");
  await form.getByLabel("Starts (your time)").fill(tomorrowAtTen());
  await form.getByLabel("With whom").fill("Lina");
  await form.getByLabel("Meeting link").fill("https://meet.example.com/abc");
  await expect(form.getByLabel("Result")).toBeDisabled();
  await expectNoSeriousAccessibilityProblems(page);
  await form.getByRole("button", { name: "Save round" }).dblclick();

  await expect(panel.getByText("Client technical · Video · Pending")).toHaveCount(1);
  await expect(panel.getByRole("link", { name: "Join the meeting" })).toHaveAttribute(
    "href",
    "https://meet.example.com/abc",
  );
  await expectNoSeriousAccessibilityProblems(page);

  await panel.getByText("Prepare for this round").click();
  await panel.getByRole("button", { name: "30 minutes" }).click();
  await expect(panel.getByRole("list", { name: "Your plan" })).toContainText(
    "25 min · Go through the likely questions.",
  );
  await expect(panel.getByRole("list", { name: "Skills the job names" })).toContainText(
    "Airflow: no confirmed story yet: answer honestly",
  );
  await expectNoSeriousAccessibilityProblems(page);

  const saving = page.waitForEvent("download");
  await panel.getByRole("link", { name: "Download .ics" }).click();
  const file = await saving;
  expect(file.suggestedFilename()).toMatch(/^interview-\d{4}-\d{2}-\d{2}\.ics$/);
  const text = await readFile(await file.path(), "utf8");
  expect(text).toContain("BEGIN:VEVENT");
  expect(text).toContain("SUMMARY:Client technical: Senior Data Engineer at Acme Analytics");
  expect(text).toContain("URL:https://meet.example.com/abc");

  await page.getByRole("button", { name: "Interviews" }).click();
  await expect(page).toHaveURL("/applications?view=table&tab=interviews");
  const upcoming = page.getByRole("region", { name: "Upcoming interviews" });
  await expect(upcoming.getByRole("link", { name: "Senior Data Engineer" })).toBeVisible();
  await expect(upcoming.getByText("Client technical · Video · Pending")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Today" }).click();
  const next = page.getByRole("region", { name: "Coming up" });
  await expect(next.getByText("Client technical · Video · Pending")).toBeVisible();
  await expect(next.getByRole("link", { name: "Join the meeting" })).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);
});

test("Settings shows the job sources and the CSV export link", async ({ page }) => {
  await page.goto("/settings");
  const sources = page.getByRole("region", { name: "Job sources" });
  await expect(sources.getByText("3 boards: 1 OK, 1 failing, 1 paused.")).toBeVisible();
  await sources.getByText("Show every board").click();
  await expect(sources.getByRole("row", { name: /Example Bank/ })).toContainText("Failing");

  const csv = page
    .getByRole("region", { name: "Export" })
    .getByRole("link", { name: "Download my applications (CSV)" });
  await expect(csv).toHaveAttribute("href", "/api/v1/applications/export.csv");
  await expect(csv).toHaveAttribute("download", "");
  await expectNoSeriousAccessibilityProblems(page);
});
