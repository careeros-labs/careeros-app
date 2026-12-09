// Development and test builds only: filling uses a made-up person until the real profile exists.
import { browser } from "wxt/browser";
import { copyList } from "../../lib/copy-list";
import { loadSwitches, saveSwitches, showSettings } from "../../lib/fill-settings";
import { SAMPLE_LABEL, SAMPLE_PROFILE } from "../../lib/sample-profile";
import { activeTab } from "./active-tab";

export function showFillTools(box: HTMLElement, status: HTMLElement): void {
  const doc = box.ownerDocument;
  const label = doc.createElement("p");
  label.textContent = SAMPLE_LABEL;
  const fill = doc.createElement("button");
  fill.type = "button";
  fill.textContent = "Fill this page";
  fill.addEventListener("click", () => void askToFill(status));
  const details = doc.createElement("details");
  const summary = doc.createElement("summary");
  summary.textContent = "Fill settings";
  const settings = doc.createElement("div");
  details.append(summary, settings);
  box.append(label, fill, details);
  loadSwitches(browser.storage.local).then(
    (switches) =>
      showSettings(settings, switches, (next) => void saveSwitches(browser.storage.local, next)),
    () => (settings.textContent = "Fill settings could not be loaded."),
  );
}

async function askToFill(status: HTMLElement) {
  try {
    await browser.tabs.sendMessage((await activeTab()).id, { type: "fill-page" });
    status.textContent = "Check the panel on the page, then click Fill.";
  } catch {
    status.textContent =
      "Open a job application on Greenhouse, Lever, Ashby, Workable or Workday, then try again. Or copy your answers and paste them yourself:";
    status.append(copyList(status.ownerDocument, SAMPLE_PROFILE));
  }
}
