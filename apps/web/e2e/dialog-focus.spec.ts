import { type Locator, type Page, expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

// Tab and Shift+Tab many times: the focus never reaches the page behind the open modal dialog.
// A native modal dialog lets Tab pass once through the browser's own bar (the body here), then back.
async function expectTabStaysInside(page: Page, dialog: Locator) {
  for (const key of ["Tab", "Shift+Tab"]) {
    let last = "inside";
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press(key);
      const where = await dialog.evaluate((el) => {
        const active = document.activeElement;
        if (el.contains(active)) return "inside";
        return active === document.body ? "body" : (active?.outerHTML.slice(0, 120) ?? "none");
      });
      const fine = where === "inside" || (where === "body" && last === "inside");
      expect(fine, `${key} ${i + 1}: ${where}`).toBe(true);
      last = where;
    }
  }
}

for (const phone of [false, true]) {
  test.describe(phone ? "phone" : "desktop", () => {
    if (phone) test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

    test("the command palette keeps the focus inside and gives it back when it closes", async ({
      page,
    }) => {
      await page.goto("/");
      const palette = page.getByRole("dialog", { name: "Command palette" });
      const search = page.getByRole("button", { name: /Search/ });

      await search.click();
      await expect(palette).toBeVisible();
      await expectTabStaysInside(page, palette);
      await page.keyboard.press("Escape");
      await expect(palette).toBeHidden();
      await expect(search).toBeFocused();

      // Opened with the shortcut from a link: the link gets the focus back.
      const jobs = page.getByRole("link", { name: "Jobs", exact: true }).first();
      await jobs.focus();
      await page.keyboard.press("Control+k");
      await expect(palette).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(jobs).toBeFocused();
    });

    test("the user menu closes with Escape and gives the focus back", async ({ page }) => {
      test.skip(phone, "The user menu sits in the sidebar, which phones do not show.");
      await page.goto("/");
      const menuButton = page.getByRole("button", { name: /Ravi|@/ }).last();
      await menuButton.click();
      const signOut = page.getByRole("button", { name: "Sign out" });
      await expect(signOut).toBeVisible();
      await expect(menuButton).toHaveAttribute("aria-expanded", "true");
      await page.keyboard.press("Tab");
      await expect(signOut).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(signOut).toBeHidden();
      await expect(menuButton).toHaveAttribute("aria-expanded", "false");
      await expect(menuButton).toBeFocused();
    });

    for (const title of ["Compare pay", "Take now or wait?"]) {
      test(`${title}: Escape and Close give the focus back to its button`, async ({ page }) => {
        await page.addInitScript(() => localStorage.setItem("careeros.mock.pipeline", "1"));
        await page.goto("/applications?open=0193b0a0-0000-7000-8000-00000000c010");
        await page.getByRole("tab", { name: "Offer" }).click();
        const button = page.getByRole("button", { name: title, exact: true });
        const dialog = page.getByRole("dialog", { name: title });

        await button.click();
        await expect(dialog).toBeVisible();
        await expectTabStaysInside(page, dialog);
        await page.keyboard.press("Escape");
        await expect(dialog).toBeHidden();
        await expect(button).toBeFocused();

        await button.click();
        await dialog.getByRole("button", { name: "Close" }).click();
        await expect(dialog).toBeHidden();
        await expect(button).toBeFocused();
      });
    }

    test("delete account: the focus lands on the next control after each step", async ({
      page,
    }) => {
      await page.goto("/settings");
      const section = page.getByRole("region", { name: "Your data" });
      const ask = section.getByRole("button", { name: "Delete my account…" });
      const dialog = page.getByRole("dialog", { name: "Delete your account?" });

      await ask.click();
      await expectTabStaysInside(page, dialog);
      await page.keyboard.press("Escape");
      await expect(dialog).toBeHidden();
      await expect(ask).toBeFocused();

      // The button that opened it is gone after the delete: Cancel deletion takes its place.
      await ask.click();
      await dialog.getByRole("button", { name: "Delete my account" }).click();
      await expect(dialog).toBeHidden();
      const cancel = section.getByRole("button", { name: "Cancel deletion" });
      await expect(cancel).toBeFocused();

      await cancel.click();
      await expect(section.getByText("Deletion cancelled. Your account stays.")).toBeVisible();
      await expect(ask).toBeFocused();
    });

    test("the RTR form and its conflict notice keep track of the focus", async ({ page }) => {
      await page.goto("/network?tab=rtr");
      const form = page.getByRole("form", { name: "Log an RTR" });
      async function logRtr(vendor: string) {
        await page.getByRole("button", { name: "Log an RTR" }).click();
        await expect(form.getByLabel("Vendor", { exact: true })).toBeFocused();
        await form.getByLabel("Vendor", { exact: true }).fill(vendor);
        await form.getByLabel("Job title").fill("Senior Data Engineer");
        await form.getByLabel("End client", { exact: true }).fill("Example Bank");
        await form.getByRole("button", { name: "Save RTR" }).click();
      }
      await logRtr("Arjun Staffing");
      await expect(page.getByRole("article", { name: "Senior Data Engineer" })).toBeVisible();
      // The form closed after saving: the button that opened it has the focus again.
      await expect(page.getByRole("button", { name: "Log an RTR" })).toBeFocused();

      await logRtr("Meera Tech");
      const notice = page.getByRole("alertdialog", { name: "Maybe the same job" });
      await expect(notice).toBeVisible();
      await expectTabStaysInside(page, notice);
      await page.keyboard.press("Escape");
      await expect(notice).toBeHidden();
      // Save RTR kept the focus while it waited for the check (busy, not disabled), so it gets it back.
      await expect(form.getByRole("button", { name: "Save RTR" })).toBeFocused();

      await form.getByRole("button", { name: "Save RTR" }).click();
      await notice.getByRole("button", { name: "Keep Arjun Staffing" }).click();
      await expect(notice).toBeHidden();
      await expect(page.getByRole("button", { name: "Log an RTR" })).toBeFocused();
    });

    test("a two-click delete puts the focus on Keep, and Keep or Escape gives it back", async ({
      page,
    }) => {
      await page.goto("/me/status");
      const form = page.getByRole("form", { name: "Add a date" });
      const inTwoMonths = new Date(Date.now() + 60 * 86_400_000).toISOString().slice(0, 10);
      await form.getByLabel("End date", { exact: true }).fill(inTwoMonths);
      await form.getByRole("checkbox").check();
      await form.getByRole("button", { name: "Save date" }).click();
      await expect(page.getByRole("article", { name: "EAD ends" })).toBeVisible();

      const ask = page.getByRole("button", { name: "Delete all my dates" });
      await ask.click();
      await expect(page.getByRole("button", { name: "Keep them" })).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(ask).toBeFocused();

      await ask.click();
      await page.keyboard.press("Escape");
      await expect(ask).toBeFocused();

      // After the delete the button is gone too: the focus starts the form to add a date again.
      await ask.click();
      await page.getByRole("button", { name: "Yes, delete all" }).click();
      await expect(page.getByText("No dates stored.", { exact: false })).toBeVisible();
      await expect(form.getByLabel("Which date")).toBeFocused();
    });

    test("a deleted story hands the focus to the next story, the one before, then the heading", async ({
      page,
    }) => {
      await page.goto("/evidence");
      const form = page.getByRole("form", { name: "Add a story" });
      const stories = page.getByRole("region", { name: "Your stories" });
      for (const story of ["Moved reports to Snowflake.", "Cut costs.", "Led a team."]) {
        await form.getByLabel("What you did").fill(story);
        await form.getByRole("button", { name: "Save story" }).click();
        await expect(stories).toContainText(story);
      }
      const item = (text: string) => stories.getByRole("listitem").filter({ hasText: text });
      async function remove(text: string) {
        await item(text).getByRole("button", { name: "Delete" }).click();
        await item(text).getByRole("button", { name: "Yes, delete" }).click();
        await expect(item(text)).toHaveCount(0);
      }

      await remove("Cut costs.");
      await expect(item("Led a team.").getByRole("button", { name: "Delete" })).toBeFocused();
      await remove("Led a team.");
      await expect(
        item("Moved reports to Snowflake.").getByRole("button", { name: "Delete" }),
      ).toBeFocused();
      await remove("Moved reports to Snowflake.");
      await expect(stories.getByRole("heading", { name: "Your stories" })).toBeFocused();
    });

    test("a withdrawn RTR puts the focus on its own heading", async ({ page }) => {
      await page.goto("/network?tab=rtr");
      await page.getByRole("button", { name: "Log an RTR" }).click();
      const form = page.getByRole("form", { name: "Log an RTR" });
      await form.getByLabel("Vendor", { exact: true }).fill("Arjun Staffing");
      await form.getByLabel("Job title").fill("Senior Data Engineer");
      await form.getByLabel("End client", { exact: true }).fill("Example Bank");
      await form.getByRole("button", { name: "Save RTR" }).click();

      const card = page.getByRole("article", { name: "Senior Data Engineer" });
      await card.getByRole("button", { name: "Withdraw" }).click();
      await card.getByRole("button", { name: "Yes, withdraw" }).click();
      await expect(card.getByText("Withdrawn")).toBeVisible();
      await expect(card.getByRole("heading", { name: "Senior Data Engineer" })).toBeFocused();
    });

    test("Save this search gives the focus back to its button after Cancel and Save", async ({
      page,
    }) => {
      await page.goto("/jobs?tax_terms=c2c");
      if (phone) await page.locator("summary", { hasText: "More" }).click(); // folded on a phone
      const toggle = page.getByRole("button", { name: "Save this search" });
      await toggle.click();
      await page.getByRole("button", { name: "Cancel" }).click();
      await expect(page.getByRole("textbox", { name: "Name" })).toBeHidden();
      await expect(toggle).toBeFocused();

      await toggle.click();
      await page.getByRole("textbox", { name: "Name" }).press("Enter");
      await expect(page.getByText("Saved.")).toBeVisible();
      await expect(toggle).toBeFocused();
    });
  });
}
