import { type Page, expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

/** Every control a thumb taps, at least 44 px tall (WCAG 2.5.5). A checkbox or radio is measured
 * by its label, which is what the thumb hits. A link inside a sentence is the WCAG inline
 * exception and is left out. Returns what is too small, with its size, so a failure says where. */
async function tooSmall(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const controls = document.querySelectorAll<HTMLElement>(
      "main button, main a[href], main input, main select, main textarea, main [role=switch]",
    );
    for (const el of controls) {
      if (el instanceof HTMLInputElement && el.type === "hidden") continue;
      const target =
        el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio")
          ? (el.closest("label") ?? el)
          : el;
      const box = target.getBoundingClientRect();
      if (box.width <= 1 || box.height <= 1) continue; // not shown (sr-only or hidden)
      if (
        el.tagName === "A" &&
        el.closest("p, li, dd") &&
        getComputedStyle(el).display === "inline"
      )
        continue; // a link inside a sentence
      if (box.height < 44) {
        const label =
          (el as HTMLInputElement).labels?.[0]?.textContent ??
          el.getAttribute("aria-label") ??
          el.textContent ??
          "";
        const type = el instanceof HTMLInputElement ? `[${el.type}]` : "";
        out.push(
          `${el.tagName.toLowerCase()}${type} "${label.trim().slice(0, 40)}" ${Math.round(box.height)}px`,
        );
      }
    }
    return out;
  });
}

for (const path of ["/me", "/settings"]) {
  test(`F3.1: every control on ${path} is at least 44 px tall at 390 px`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(path);
    await expect(page.locator("main h1")).toBeAttached();
    await page.waitForLoadState("networkidle");
    expect(await tooSmall(page)).toEqual([]);
  });
}
