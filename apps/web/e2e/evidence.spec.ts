import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

test("Ravi brings a resume line in as a draft, confirms it, and adds a story", async ({ page }) => {
  await page.goto("/evidence");
  await expect(page.getByText("No confirmed stories yet.")).toBeVisible();
  await expectNoSeriousAccessibilityProblems(page);

  await page.getByRole("button", { name: "Bring in lines from my resume" }).click();
  const drafts = page.getByRole("region", { name: "1 draft waits for your OK" });
  await expect(drafts).toContainText("Built nightly pipelines in Spark");
  await expectNoSeriousAccessibilityProblems(page);
  await drafts.getByRole("button", { name: "Confirm" }).click();
  const stories = page.getByRole("region", { name: "Your stories" });
  await expect(stories).toContainText("Built nightly pipelines in Spark");
  await expect(page.getByText("1 skill proven, 0 mentioned.")).toBeVisible();

  const form = page.getByRole("form", { name: "Add a story" });
  await form.getByLabel("What you did").fill("Moved reports to Snowflake.");
  await form.getByRole("button", { name: "Save story" }).click();
  await expect(stories).toContainText("Moved reports to Snowflake.");
  await expectNoSeriousAccessibilityProblems(page);

  const make = page.getByRole("form", { name: "Make a case study" });
  await make.getByLabel("Title").fill("Faster nightly loads");
  await make
    .getByRole("checkbox", { name: "Built nightly pipelines in Spark for 40 teams." })
    .check();
  await make.getByRole("button", { name: "Make case study" }).click();
  await expect(page.getByRole("article", { name: "Faster nightly loads" })).toContainText(
    "What I built: Built nightly pipelines in Spark",
  );
  await expect(page.getByRole("link", { name: "Download case studies as JSON" })).toBeVisible();
  const spoken = page.getByRole("list", { name: "Say it out loud" });
  await expect(spoken).toContainText("30 seconds: Built nightly pipelines in Spark for 40 teams.");
  await expectNoSeriousAccessibilityProblems(page);
});
