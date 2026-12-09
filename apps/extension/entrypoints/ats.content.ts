import { browser } from "wxt/browser";
import { defineContentScript } from "wxt/utils/define-content-script";
import { ATS_HOSTS } from "../lib/ats-hosts";
import { planPage } from "../lib/fill-page";
import { loadSwitches } from "../lib/fill-settings";
import type { FillMessage } from "../lib/fill-snapshot";
import { showPanel } from "../lib/panel";

export default defineContentScript({
  matches: ATS_HOSTS,
  main() {
    const worker = browser.runtime.getURL("/background.js");
    browser.runtime.onMessage.addListener((message: unknown, sender) => {
      // Profile values come only from our background worker, once per Fill click; the page itself
      // cannot reach this listener. They live only in this call and the closed panel.
      if (sender.id !== browser.runtime.id || sender.url !== worker) return undefined;
      const request = fillRequest(message);
      if (!request) return undefined;
      return loadSwitches(browser.storage.local).then((switches) => {
        const plan = planPage(document, request.profile, switches);
        showPanel(document, plan, request.profile, request.label);
        return { fields: plan.length };
      });
    });
  },
});

function fillRequest(message: unknown): FillMessage | null {
  if (typeof message !== "object" || message === null) return null;
  // Only our own worker gets here (checked by the caller), so the shape is the one it sends.
  const { type, profile, label } = message as Partial<FillMessage>;
  if (type !== "fill-page" || typeof profile !== "object" || profile === null) return null;
  return { type, profile, label };
}
