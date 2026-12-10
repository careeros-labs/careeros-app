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

test("Ravi answers three questions about Kafka and gets a draft to confirm", async ({ page }) => {
  await page.goto("/evidence");
  const section = page.getByRole("region", { name: "Prove a skill your jobs ask for" });
  await expect(section).toContainText("Kafka: 3 matching jobs name it, proof now mentioned.");
  await section.getByRole("button", { name: "Answer questions about Kafka" }).click();
  const form = section.getByRole("form", { name: "Questions about Kafka" });
  await form.getByLabel("What did you build or change with Kafka?").fill("A payments stream.");
  await form.getByLabel("Which tools did you use, and how?").fill("Kafka Streams for joins.");
  await form
    .getByLabel("What changed after? Give a number only if you know it.")
    .fill("Fewer late payments.");
  await expectNoSeriousAccessibilityProblems(page);
  await form.getByRole("button", { name: "Save as a draft" }).click();
  await expect(section).toContainText("Saved a draft about Kafka.");
  const drafts = page.getByRole("region", { name: "1 draft waits for your OK" });
  await expect(drafts).toContainText("A payments stream.");
  await expectNoSeriousAccessibilityProblems(page);
});

test("Ravi has not used Kafka, plans a small project, and its result becomes a draft", async ({
  page,
}) => {
  await page.goto("/evidence");
  const section = page.getByRole("region", { name: "Prove a skill your jobs ask for" });
  await section.getByRole("button", { name: "Answer questions about Kafka" }).click();
  await section.getByRole("button", { name: "I have not done this: plan a small project" }).click();
  const projects = page.getByRole("region", { name: "Small projects to prove a skill" });
  const card = projects.getByRole("article", { name: "Kafka: Planned" });
  await expect(card).toContainText("About 12 hours (a rough guess).");
  await expectNoSeriousAccessibilityProblems(page);
  await card.getByRole("button", { name: "I started" }).click();
  const started = projects.getByRole("article", { name: "Kafka: In progress" });
  await started.getByRole("button", { name: "It is done" }).click();
  const form = started.getByRole("form", { name: "Your result for Kafka" });
  await form.getByLabel("What did you build or change with Kafka?").fill("A 311 calls pipeline.");
  await form.getByLabel("Which tools did you use, and how?").fill("Kafka topics per call type.");
  await form
    .getByLabel("What changed after? Give a number only if you know it.")
    .fill("Loads in 4 minutes.");
  await form.getByRole("button", { name: "Save as a draft" }).click();
  await expect(projects.getByRole("article", { name: "Kafka: Done" })).toBeVisible();
  const drafts = page.getByRole("region", { name: "1 draft waits for your OK" });
  await expect(drafts).toContainText("A 311 calls pipeline.");
  await expect(drafts).toContainText("from the interview");
  await expectNoSeriousAccessibilityProblems(page);
});
