import { ATS_CASES, COPY_ONLY, EMBEDDED, HIDDEN_EMBEDS, JOB_PAGE } from "./ats-pages";
import { expect, openInFront, signIn, test, waitForFormFrames } from "./fixtures";
import { clickInPanel, panelButtons, panelText } from "./panel";

for (const ats of ATS_CASES) {
  test(`${ats.name} form: fills only Sure fields from the profile and never submits`, async ({
    api,
    context,
    popup,
  }) => {
    await signIn(popup);
    const page = await openInFront(context, ats.url);
    await waitForFormFrames(context);
    // The profile is read only on the Fill click.
    expect(api.seen.snapshots).toBe(0);
    await popup.getByRole("button", { name: "Fill this page" }).click();
    await expect.poll(() => panelText(page)).toContain("Sure");
    expect(api.seen.snapshots).toBe(1);
    // The user's own profile, so no sample warning.
    expect(await panelText(page)).not.toContain("Sample data");
    expect(await panelText(page)).toContain("Always ask me");
    await clickInPanel(page, "Fill");
    for (const [id, value] of Object.entries(ats.filled)) {
      await expect(page.locator(`[id="${id}"]`)).toHaveValue(value);
    }
    const count = Object.keys(ats.filled).length;
    await expect
      .poll(() => panelText(page))
      .toContain(`Filled ${count} ${count === 1 ? "field" : "fields"}.`);
    for (const selector of ats.untouched) {
      const untouched = await page
        .locator(selector)
        .evaluate((el) =>
          el instanceof HTMLInputElement && (el.type === "radio" || el.type === "checkbox")
            ? !el.checked
            : "value" in el && el.value === "",
        );
      expect(untouched, selector).toBe(true);
    }
    // Give a late submit or click time to happen, so it would be caught too.
    await page.waitForTimeout(500);
    await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
    await expect(page.locator("body")).not.toHaveAttribute("data-clicked");
  });
}

test("Fill attaches the resume, checks the page shows its name, and never clicks Autofill", async ({
  api,
  context,
  popup,
}) => {
  await signIn(popup);
  const page = await openInFront(context, ATS_CASES[0]?.url ?? "");
  await waitForFormFrames(context);
  expect(api.seen.resumes).toBe(0);
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect.poll(() => panelText(page)).toContain("Sure");
  await clickInPanel(page, "Fill");
  await expect.poll(() => panelText(page)).toContain("Attached ravi-kumar.pdf.");
  expect(api.seen.resumes).toBe(1);
  const names = await page
    .locator("#resume")
    .evaluate((el) =>
      el instanceof HTMLInputElement ? [...(el.files ?? [])].map((f) => f.name) : [],
    );
  expect(names).toEqual(["ravi-kumar.pdf"]);
  await expect(page.locator("#resume-name")).toHaveText("ravi-kumar.pdf");
  await page.waitForTimeout(500);
  await expect(page.locator("body")).not.toHaveAttribute("data-autofilled");
  await expect(page.locator("body")).not.toHaveAttribute("data-clicked");
});

test("shows a preview of the job on the page", async ({ context, popup }) => {
  await openInFront(context, JOB_PAGE.url);
  await popup.getByRole("button", { name: "Save this job" }).click();
  const status = popup.getByRole("status");
  await expect(status).toContainText("Example Bank");
  await expect(status).toContainText("boards.greenhouse.io");
  await expect(status).toContainText("Company (as the page says)");
  // Signed out: nothing is sent, and the popup says how to save.
  await expect(status).toContainText("Sign in to save jobs to CareerOS.");
});

test("Fill settings: a field set to never fill stays empty", async ({ context, popup }) => {
  await signIn(popup);
  await popup.getByText("Fill settings").click();
  await popup.getByLabel("Email", { exact: true }).selectOption("never");
  await popup.reload();
  await popup.getByText("Fill settings").click();
  await expect(popup.getByLabel("Email", { exact: true })).toHaveValue("never");

  const page = await openInFront(context, ATS_CASES[0]?.url ?? "");
  await waitForFormFrames(context);
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect.poll(() => panelText(page)).toContain("Never fill: your setting");
  await clickInPanel(page, "Fill");
  await expect.poll(() => panelText(page)).toContain("Filled 1 field.");
  await expect(page.locator("#fn")).toHaveValue("Ravi");
  await expect(page.locator("#em")).toHaveValue("");
});

test("copy panel: copies a value on click when nothing is Sure", async ({ context, popup }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"], {
    origin: new URL(COPY_ONLY.url).origin,
  });
  await signIn(popup);
  const page = await openInFront(context, COPY_ONLY.url);
  await waitForFormFrames(context);
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect.poll(() => panelButtons(page)).toContain("Copy Email");
  expect(await panelButtons(page)).not.toContain("Fill");
  // The page's own scripts cannot open the panel or read the profile values in it.
  const pageSees = await page.evaluate(() => ({
    root: document.querySelector("careeros-fill-panel")?.shadowRoot,
    text: document.body.innerText,
  }));
  expect(pageSees.root).toBeNull();
  expect(pageSees.text).not.toContain("ravi@example.com");
  await clickInPanel(page, "Copy Email");
  await expect.poll(() => panelText(page)).toContain("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("ravi@example.com");
  await expect(page.locator("#why")).toHaveValue("");
  await expect(page.locator("#auth")).toHaveValue("");
  await page.waitForTimeout(500);
  await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
  await expect(page.locator("body")).not.toHaveAttribute("data-clicked");
});

test("does not run on a site outside the ATS list", async ({ context, popup }) => {
  await signIn(popup);
  const page = await openInFront(context, "https://careers.example.com/apply");
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect(popup.getByRole("status")).toContainText("Open a job application on Greenhouse");
  await expect(popup.getByRole("button", { name: "Copy Email" })).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
});

test("signed out: no Fill button, and the popup says to sign in", async ({ api, popup }) => {
  await expect(popup.getByText("Sign in to fill forms")).toBeVisible();
  await expect(popup.getByRole("button", { name: "Fill this page" })).toHaveCount(0);
  await expect(popup.getByText("Fill settings")).toHaveCount(0);
  expect(api.seen.snapshots).toBe(0);
});

test("no contact details yet: says where to add them and fills nothing", async ({
  api,
  context,
  popup,
}) => {
  api.next.snapshot = { status: 404, json: { error: { code: "not_found", message: "x" } } };
  await signIn(popup);
  const page = await openInFront(context, ATS_CASES[0]?.url ?? "");
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect(popup.getByRole("status")).toContainText(
    "Add your contact details in CareerOS (Me → Contact) to fill forms",
  );
  await page.waitForTimeout(500);
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(page.locator("#fn")).toHaveValue("");
});

test("embedded form: fills only the ATS iframe; the company page and other frames get nothing", async ({
  api,
  context,
  popup,
}) => {
  await signIn(popup);
  const page = await openInFront(context, EMBEDDED.url);
  await waitForFormFrames(context);
  const form = page.frame({ url: EMBEDDED.formUrl });
  const widget = page.frame({ url: EMBEDDED.widgetUrl });
  if (!form || !widget) throw new Error("the fixture frames did not load");

  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect(popup.getByRole("status")).toContainText("Check the panel on the page");
  await expect.poll(() => panelText(form)).toContain("Sure");
  await clickInPanel(form, "Fill");
  for (const [id, value] of Object.entries(EMBEDDED.filled)) {
    await expect(form.locator(`[id="${id}"]`)).toHaveValue(value);
  }
  expect(api.seen.snapshots).toBe(1);
  // The form's ATS has a question map (CO-APP-14); asking for it never ends the sign-in.
  expect(api.seen.paths).toContain("GET /api/v1/fill/question-map");
  await popup.reload();
  await expect(popup.getByText("Signed in as ravi@example.com")).toBeVisible();

  // The company page and the chat widget: no panel, no values.
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(page.locator("#alerts")).toHaveValue("");
  expect(await page.content()).not.toContain("ravi@example.com");
  await expect(widget.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(widget.locator("#em")).toHaveValue("");
  expect(await widget.content()).not.toContain("ravi@example.com");
  await expect(form.locator("body")).not.toHaveAttribute("data-submitted");
});

for (const hidden of HIDDEN_EMBEDS) {
  test(`${hidden.name}: no panel, no fill and no profile request`, async ({
    api,
    context,
    popup,
  }) => {
    await signIn(popup);
    const page = await openInFront(context, hidden.url);
    await waitForFormFrames(context);
    const form = page.frame({ url: hidden.formUrl });
    if (!form) throw new Error("the fixture frame did not load");

    await popup.getByRole("button", { name: "Fill this page" }).click();
    await expect(popup.getByRole("status")).toContainText(
      "The form on this page is hidden, so CareerOS won't fill it.",
    );
    expect(api.seen.snapshots).toBe(0);
    await page.waitForTimeout(500);
    await expect(form.locator("careeros-fill-panel")).toHaveCount(0);
    for (const id of Object.keys(EMBEDDED.filled)) {
      await expect(form.locator(`[id="${id}"]`)).toHaveValue("");
    }
  });
}
