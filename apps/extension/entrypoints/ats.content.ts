import { browser } from "wxt/browser";
import { defineContentScript } from "wxt/utils/define-content-script";
import { ATS_HOSTS } from "../lib/ats-hosts";
import { planPage } from "../lib/fill-page";
import { showPanel } from "../lib/panel";
import { SAMPLE_PROFILE } from "../lib/sample-profile";

export default defineContentScript({
  matches: ATS_HOSTS,
  main() {
    browser.runtime.onMessage.addListener((message: unknown, sender) => {
      // Only our own popup may ask; the page itself cannot reach this listener.
      if (sender.id !== browser.runtime.id || !isFillRequest(message)) return undefined;
      const plan = planPage(document, SAMPLE_PROFILE);
      showPanel(document, plan);
      return Promise.resolve({ fields: plan.length });
    });
  },
});

function isFillRequest(message: unknown): boolean {
  return (
    typeof message === "object" &&
    message !== null &&
    "type" in message &&
    message.type === "fill-page"
  );
}
