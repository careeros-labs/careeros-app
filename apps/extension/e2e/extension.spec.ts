import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import path from "node:path";
import { ATS_CASES, COPY_ONLY } from "./ats-pages";
import { clickInPanel, panelButtons, panelText } from "./panel";

const EXTENSION = path.resolve(import.meta.dirname, "../.output/chrome-mv3");

const JOB = `<!doctype html><title>Data Engineer</title>
<script type="application/ld+json">${JSON.stringify({
  "@type": "JobPosting",
  title: "Data Engineer",
  hiringOrganization: { name: "Example Bank" },
  jobLocation: { address: { addressLocality: "Austin", addressRegion: "TX" } },
  employmentType: "CONTRACTOR",
  datePosted: "2026-12-01",
  url: "https://boards.greenhouse.io/examplebank/jobs/4242",
})}</script><h1>Data Engineer</h1>`;

const GREENHOUSE_FORM = ATS_CASES[0]?.html ?? "";
const PAGES: Record<string, string> = {
  ...Object.fromEntries(ATS_CASES.map((c) => [c.url, c.html])),
  "https://boards.greenhouse.io/examplebank/jobs/4242": JOB,
  "https://careers.example.com/apply": GREENHOUSE_FORM,
  [COPY_ONLY.url]: COPY_ONLY.html,
};

const test = base.extend<{ context: BrowserContext; popup: Page }>({
  context: async ({ playwright }, use) => {
    const context = await playwright.chromium.launchPersistentContext("", {
      channel: "chromium",
      args: [`--disable-extensions-except=${EXTENSION}`, `--load-extension=${EXTENSION}`],
    });
    // Never the real internet: every request gets a fixture page or is refused.
    await context.route("**/*", (route) => {
      const url = route.request().url();
      // The extension's own files (chrome-extension://) load as usual.
      if (!url.startsWith("http")) return route.continue();
      const body = PAGES[url];
      return body
        ? route.fulfill({ body, contentType: "text/html; charset=utf-8" })
        : route.abort();
    });
    await use(context);
    await context.close();
  },
  popup: async ({ context }, use) => {
    const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
    const popup = await context.newPage();
    const extensionId = new URL(worker.url()).host;
    await popup.goto(`chrome-extension://${extensionId}/popup.html`);
    await use(popup);
  },
});

// The popup acts on the active tab, so the page under test is brought to the front first.
async function openInFront(context: BrowserContext, url: string) {
  const page = await context.newPage();
  await page.goto(url);
  await page.bringToFront();
  return page;
}

for (const ats of ATS_CASES) {
  test(`${ats.name} form: fills only Sure fields and never submits`, async ({ context, popup }) => {
    const page = await openInFront(context, ats.url);
    await popup.getByRole("button", { name: "Fill this page" }).click();
    await expect.poll(() => panelText(page)).toContain("Sure");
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

test("shows a preview of the job on the page", async ({ context, popup }) => {
  await openInFront(context, "https://boards.greenhouse.io/examplebank/jobs/4242");
  await popup.getByRole("button", { name: "Save this job" }).click();
  const status = popup.getByRole("status");
  await expect(status).toContainText("Example Bank");
  await expect(status).toContainText("boards.greenhouse.io");
  await expect(status).toContainText("Saving to CareerOS comes with sign-in");
});

test("Fill settings: a field set to never fill stays empty", async ({ context, popup }) => {
  await popup.getByText("Fill settings").click();
  await popup.getByLabel("Email", { exact: true }).selectOption("never");
  await popup.reload();
  await popup.getByText("Fill settings").click();
  await expect(popup.getByLabel("Email", { exact: true })).toHaveValue("never");

  const page = await openInFront(context, ATS_CASES[0]?.url ?? "");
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
  const page = await openInFront(context, COPY_ONLY.url);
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
  const page = await openInFront(context, "https://careers.example.com/apply");
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect(popup.getByRole("status")).toContainText("Open a job application on Greenhouse");
  await expect(popup.getByRole("button", { name: "Copy Email" })).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
});
