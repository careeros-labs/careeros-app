import { browser } from "wxt/browser";
import { copyList } from "../../lib/copy-list";
import { loadSwitches, saveSwitches, showSettings } from "../../lib/fill-settings";
import type { FillReply } from "../../lib/fill-snapshot";
import { SAMPLE_LABEL } from "../../lib/sample-profile";
import { activeTab } from "./active-tab";

/** Fill button and Fill settings. The profile itself is read only when Fill is clicked. */
export function showFillTools(box: HTMLElement, status: HTMLElement): void {
  const doc = box.ownerDocument;
  const fill = doc.createElement("button");
  fill.type = "button";
  fill.textContent = "Fill this page";
  fill.addEventListener("click", () => void askToFill(status));
  const details = doc.createElement("details");
  const summary = doc.createElement("summary");
  summary.textContent = "Fill settings";
  const settings = doc.createElement("div");
  details.append(summary, settings);
  box.replaceChildren(fill, details);
  // MODE is fixed at build time, so only development builds contain the sample person.
  if (import.meta.env.MODE === "development") {
    const label = doc.createElement("p");
    label.textContent = SAMPLE_LABEL;
    box.prepend(label);
  }
  // The switches live on the API (also under Settings in CareerOS), so both places show one list.
  const send = (message: object) => browser.runtime.sendMessage(message);
  loadSwitches(send).then(
    (switches) =>
      showSettings(settings, switches, (next) => {
        void saveSwitches(send, next).then((saved) => {
          status.textContent = saved ? "Fill setting saved." : "Could not save that. Try again.";
        });
      }),
    () => (settings.textContent = "Fill settings could not be loaded. Sign in and try again."),
  );
}

async function askToFill(status: HTMLElement) {
  let reply: FillReply;
  try {
    reply = await browser.runtime.sendMessage({ type: "fill-page", tabId: (await activeTab()).id });
  } catch {
    reply = { ok: false, error: "CareerOS could not be reached. Please try again." };
  }
  status.textContent = reply.ok
    ? "Check the panel on the page, then click Fill."
    : (reply.error ?? "Filling did not work. Please try again.");
  // Our own popup may show the values to copy; they stay in this page and are never stored.
  if (reply.profile) status.append(copyList(status.ownerDocument, reply.profile));
}
