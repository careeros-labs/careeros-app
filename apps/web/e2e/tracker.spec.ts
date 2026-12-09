import { expect, test } from "@playwright/test";

test("Ravi saves a job, sees it in Applications, moves it to Applied and undoes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/jobs");
  await page.getByRole("list", { name: "Jobs" }).getByRole("link").first().click();
  await page.getByRole("button", { name: "Save Senior Data Engineer" }).click();
  await page.getByRole("link", { name: "Open in Applications" }).click();

  await expect(page).toHaveURL("/applications");
  const stage = page.getByRole("combobox", { name: "Stage for Senior Data Engineer" });
  await expect(stage).toHaveValue("saved");
  await stage.selectOption("applied");
  await expect(page.getByText("Moved to Applied")).toBeVisible();
  await expect(stage).toHaveValue("applied");

  await page.getByRole("button", { name: "Undo" }).click();
  await expect(stage).toHaveValue("saved");
});
