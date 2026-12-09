import { browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { authReply, createAuth } from "../lib/auth";
import { fillReply } from "../lib/fill-snapshot";
import { launchWithoutWindow } from "../lib/launch-without-window";
import { saveReply } from "../lib/save-job";
import { SAMPLE_LABEL, SAMPLE_PROFILE } from "../lib/sample-profile";

export default defineBackground(() => {
  const auth = createAuth({
    api: import.meta.env.WXT_API_BASE,
    redirectUrl: browser.identity.getRedirectURL(),
    // MODE is fixed at build time, so the shipped build does not contain the test version.
    launchWebAuthFlow:
      import.meta.env.MODE === "e2e"
        ? launchWithoutWindow
        : (details) => browser.identity.launchWebAuthFlow(details),
    session: browser.storage.session,
  });
  const fill = {
    // One message to one tab's top frame: never broadcast.
    sendToTab: (tabId: number, message: unknown) =>
      browser.tabs.sendMessage(tabId, message, { frameId: 0 }),
    // MODE is fixed at build time, so only development builds contain the sample person.
    sample:
      import.meta.env.MODE === "development"
        ? { profile: SAMPLE_PROFILE, label: SAMPLE_LABEL }
        : undefined,
  };
  const ownPages = browser.runtime.getURL("/");
  browser.runtime.onMessage.addListener(
    async (message: unknown, sender) =>
      (await authReply(message, sender, ownPages, auth)) ??
      (await saveReply(message, sender, ownPages, auth)) ??
      fillReply(message, sender, ownPages, auth, fill),
  );
});
