import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import path from "node:path";

const EXTENSION = path.resolve(import.meta.dirname, "../.output/chrome-mv3");

// A fictional Greenhouse-like form. The page records a submit or a button click, so the test can
// prove the extension never does either.
const FORM = `<!doctype html><title>Apply</title>
<form>
  <label for="fn">First name</label><input id="fn">
  <label for="em">Email</label><input id="em" type="email">
  <label for="trap">Email address</label>
  <input id="trap" tabindex="-1" style="position:absolute;left:-10000px">
  <label for="auth">Are you legally authorized to work in the United States?</label>
  <select id="auth"><option value="">Select...</option><option>Yes</option><option>No</option></select>
  <label for="co">Country</label>
  <select id="co"><option value="">Select...</option><option>United States of America</option></select>
  <button type="submit">Submit application</button>
</form>
<script>
  document.querySelector("form").addEventListener("submit", (e) => { e.preventDefault(); document.body.dataset.submitted = "yes"; });
  document.querySelector("button").addEventListener("click", () => { document.body.dataset.clicked = "yes"; });
</script>`;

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

const PAGES: Record<string, string> = {
  "https://boards.greenhouse.io/examplebank/jobs/4242/apply": FORM,
  "https://boards.greenhouse.io/examplebank/jobs/4242": JOB,
  "https://careers.example.com/apply": FORM,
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
      return body ? route.fulfill({ body, contentType: "text/html" }) : route.abort();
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

test("fills only Sure fields on an ATS form and never submits", async ({ context, popup }) => {
  const page = await openInFront(
    context,
    "https://boards.greenhouse.io/examplebank/jobs/4242/apply",
  );
  await popup.getByRole("button", { name: "Fill this page" }).click();
  const panel = page.getByRole("region", { name: "CareerOS fill plan" });
  await expect(panel).toContainText("Sure");
  await expect(panel).toContainText("Always ask me");
  await panel.getByRole("button", { name: "Fill" }).click();
  await expect(panel.getByRole("status")).toContainText("Filled 2 fields");

  await expect(page.locator("#fn")).toHaveValue("Ravi");
  await expect(page.locator("#em")).toHaveValue("ravi@example.com");
  await expect(page.locator("#auth")).toHaveValue("");
  await expect(page.locator("#co")).toHaveValue("");
  await expect(page.locator("#trap")).toHaveValue("");
  await expect(page.locator("body")).not.toHaveAttribute("data-submitted");
  await expect(page.locator("body")).not.toHaveAttribute("data-clicked");
});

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
  await expect(page.locator("careeros-fill-panel")).toHaveCount(0);
});
