import { expect, test } from "@playwright/test";

import { skipWelcome } from "./welcome";

test.beforeEach(({ page }) => skipWelcome(page));

async function saveContractPreferences(page: import("@playwright/test").Page) {
  await page.goto("/me");
  await page.getByRole("button", { name: "Contract", exact: true }).click();
  await page.getByRole("button", { name: "C2C", exact: true }).click();
  await page.getByRole("button", { name: "W2", exact: true }).click();
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Saved. Jobs now show how well they fit you.")).toBeVisible();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Jobs" }).click();
}

test("Jobs opens on saved contract choices; All clears them; Contract only brings them back", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await saveContractPreferences(page);

  const contract = page.getByRole("button", { name: "Contract only" });
  const all = page.getByRole("button", { name: "All", exact: true });
  await expect(contract).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("group", { name: "Quick filters" })).toBeVisible();
  await expect(page.getByRole("button", { name: "C2C", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  await all.click();
  await expect(all).toHaveAttribute("aria-pressed", "true");
  await expect(contract).toHaveAttribute("aria-pressed", "false");
  await expect(page).not.toHaveURL(/tax_terms|employment_type/);

  await contract.click();
  await expect(contract).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/tax_terms=c2c/);
  await expect(page).toHaveURL(/tax_terms=w2/);
});
