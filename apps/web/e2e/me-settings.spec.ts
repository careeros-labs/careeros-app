import { expect, test } from "@playwright/test";

import { expectNoSeriousAccessibilityProblems } from "./axe";
import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

for (const size of [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
]) {
  test(`Me and Settings at ${size.width}px: calm, no sideways scroll, accessible`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    await page.goto("/me");
    const known = page.getByRole("heading", { name: /Profile \d of 5 known/ });
    await expect(known).toBeVisible();
    if (size.width < 768) {
      // The first useful thing starts within 250 px of the top (56 px bar included).
      const top = (await known.boundingBox())?.y ?? 9999;
      expect(top).toBeLessThan(250);
    }
    await expectNoSeriousAccessibilityProblems(page);
    await page.screenshot({ path: `../../.ai/shots-me/me-${size.width}.png`, fullPage: true });

    await page.goto("/settings");
    for (const name of [
      "You and this device",
      "Mail and alerts",
      "Autopilot",
      "Privacy and data",
    ]) {
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
    }
    const wider = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(wider, "the page scrolls sideways").toBe(false);
    await expectNoSeriousAccessibilityProblems(page);
    await page.screenshot({
      path: `../../.ai/shots-me/settings-${size.width}.png`,
      fullPage: true,
    });
  });
}
