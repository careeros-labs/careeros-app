import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// WCAG 2.2 AA rules; a serious or critical problem fails the test, smaller ones only show in the report.
export async function expectNoSeriousAccessibilityProblems(page: Page) {
  // A pane still fading in reads as low contrast; check what the person sees once it has settled.
  await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)));
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const serious = results.violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  expect(serious.map((v) => `${v.id} (${v.nodes.length}): ${v.help}`)).toEqual([]);
}
