import { browser } from "wxt/browser";

const status = document.querySelector<HTMLParagraphElement>("#status");
const button = document.querySelector<HTMLButtonElement>("#fill");

button?.addEventListener("click", () => {
  void askToFill();
});

async function askToFill() {
  if (!status) return;
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  try {
    if (tab?.id === undefined) throw new Error("no tab");
    await browser.tabs.sendMessage(tab.id, { type: "fill-page" });
    status.textContent = "Check the panel on the page, then click Fill.";
  } catch {
    status.textContent =
      "Open a job application on Greenhouse, Lever, Ashby, Workable or Workday, then try again.";
  }
}
