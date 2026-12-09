import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import path from "node:path";
import { ATS_CASES } from "./ats-pages";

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
    const panel = page.getByRole("region", { name: "CareerOS fill plan" });
    await expect(panel).toContainText("Sure");
    await expect(panel).toContainText("Always ask me");
    await panel.getByRole("button", { name: "Fill" }).click();
    for (const [id, value] of Object.entries(ats.filled)) {
      await expect(page.locator(`[id="${id}"]`)).toHaveValue(value);
    }
    const count = Object.keys(ats.filled).length;
    await expect(panel.getByRole("status")).toContainText(`Filled ${count} fields`);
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

test("does not run on a site outside the ATS list", async ({ context, popup }) => {
  const page = await openInFront(context, "https://careers.example.com/apply");
  await popup.getByRole("button", { name: "Fill this page" }).click();
  await expect(popup.getByRole("status")).toContainText("Open a job application on Greenhouse");
  await page.waitForTimeout(500);
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
  await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
});
