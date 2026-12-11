import { AxeBuilder } from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// WCAG 2.2 AA rules; a serious or critical problem fails the test, smaller ones only show in the report.
export async function expectNoSeriousAccessibilityProblems(page: Page) {
  // A pane still fading in reads as low contrast; check what the person sees once it has settled.
  // Two frames first, so a slide that starts on the next frame is counted too.
  await page.evaluate(
    () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
  );
  await page.waitForFunction(() =>
    document.getAnimations().every((animation) => animation.playState !== "running"),
  );
  // And every pane that fades in (SLIDE_IN) is fully shown, even one drawn again after the wait
  // above began (CI, 10 Dec: 45 "low contrast" texts that were only half faded in).
  await page.waitForFunction(() =>
    [...document.querySelectorAll('[class*="starting:opacity-0"]')].every(
      (el) => getComputedStyle(el).opacity === "1",
    ),
  );
  const check = async () =>
    (
      await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze()
    ).violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  let serious = await check();
  if (serious.length) {
    // A slow machine (CI) can still be painting a hover or a pane; real problems stay after a
    // short settle, so only those fail. Same rules, same page, checked once more.
    await page.mouse.move(0, 0);
    await page.waitForTimeout(500);
    serious = await check();
  }
  // Each problem with its first elements and axe's own words (colours and ratio), so a failure on
  // CI says exactly what to fix.
  expect(
    serious.map((v) => ({
      rule: `${v.id} (${v.nodes.length}): ${v.help}`,
      first: v.nodes
        .slice(0, 3)
        .map(
          (n) =>
            `${n.target.join(" ")} | ${(n.any[0]?.message ?? n.failureSummary ?? "").slice(0, 160)}`,
        ),
    })),
  ).toEqual([]);
}
