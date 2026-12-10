import { type Page, expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

/** Every control a thumb taps, at least 44 px tall (WCAG 2.5.5). A checkbox or radio is measured
 * by its label, which is what the thumb hits. A link inside a sentence is the WCAG inline
 * exception and is left out. Returns what is too small, with its size, so a failure says where. */
async function tooSmall(page: Page, root = "main"): Promise<string[]> {
  return page.evaluate((scope) => {
    const out: string[] = [];
    const controls = document.querySelectorAll<HTMLElement>(
      ["button", "a[href]", "input", "select", "textarea", "[role=switch]"]
        .map((tag) => `${scope} ${tag}`)
        .join(", "),
    );
    for (const el of controls) {
      if (el instanceof HTMLInputElement && el.type === "hidden") continue;
      const target =
        el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio")
          ? (el.closest("label") ?? el)
          : el;
      const box = target.getBoundingClientRect();
      if (box.width <= 1 || box.height <= 1) continue; // not shown (sr-only or hidden)
      // A link with other words around it is the WCAG inline exception; a link alone is not.
      const around = el.parentElement?.textContent?.trim() ?? "";
      if (
        el.tagName === "A" &&
        getComputedStyle(el).display === "inline" &&
        around !== el.textContent?.trim()
      )
        continue;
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
  }, root);
}

for (const path of ["/me", "/settings"]) {
  test(`F3.1: every control on ${path} is at least 44 px tall at 390 px`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(path);
    await expect(page.locator("main h1")).toBeAttached();
    await page.waitForLoadState("networkidle");
    if (path === "/me") {
      // One tag, so its remove button is measured too.
      await page.getByRole("textbox", { name: "Add a job title" }).fill("Data Engineer");
      await page.getByRole("button", { name: "Add to Job titles" }).click();
      await expect(page.getByRole("button", { name: "Remove Data Engineer" })).toBeVisible();
    }
    expect(await tooSmall(page)).toEqual([]);
  });
}

test("F3.1: every control on Jobs, with its folds open, is at least 44 px tall at 390 px", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/jobs");
  await expect(page.getByRole("list", { name: "Jobs" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  // The folds hold most of the controls on a phone, so they are measured open.
  const main = page.locator("main");
  await main.getByText("More", { exact: true }).click();
  await main.getByText("Search options", { exact: true }).click();
  expect(await tooSmall(page)).toEqual([]);
});

test("F3.1: every control on Today, with a full pipeline (the new parts), is at least 44 px tall at 390 px", async ({
  page,
}) => {
  await page.addInitScript(() => localStorage.setItem("careeros.mock.pipeline", "1"));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("region", { name: "Saved", exact: true })).toBeAttached();
  await page.waitForLoadState("networkidle");
  // The new Today parts (brief, chips, board, replies, interview); older blocks are measured elsewhere.
  expect(await tooSmall(page, "[data-today-board]")).toEqual([]);
});
