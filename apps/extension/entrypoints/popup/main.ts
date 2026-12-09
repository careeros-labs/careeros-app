import { browser } from "wxt/browser";
import { previewFromBlocks, readJsonLdBlocks, showPreview } from "../../lib/job-preview";

const status = document.querySelector<HTMLDivElement>("#status");

document.querySelector("#fill")?.addEventListener("click", () => {
  void askToFill();
});
document.querySelector("#save")?.addEventListener("click", () => {
  void previewJob();
});

async function activeTabId(): Promise<number> {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  if (tab?.id === undefined) throw new Error("no tab");
  return tab.id;
}

async function askToFill() {
  if (!status) return;
  try {
    await browser.tabs.sendMessage(await activeTabId(), { type: "fill-page" });
    status.textContent = "Check the panel on the page, then click Fill.";
  } catch {
    status.textContent =
      "Open a job application on Greenhouse, Lever, Ashby, Workable or Workday, then try again.";
  }
}

// Runs only on this click, in the tab the user is looking at (activeTab), and reads only JSON-LD.
async function previewJob() {
  if (!status) return;
  try {
    const [result] = await browser.scripting.executeScript({
      target: { tabId: await activeTabId() },
      func: readJsonLdBlocks,
    });
    showPreview(status, previewFromBlocks(result?.result));
  } catch {
    status.textContent = "This page can't be read. Open a job page and try again.";
  }
}
