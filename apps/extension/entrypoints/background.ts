import { browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { authReply, createAuth } from "../lib/auth";
import { launchWithoutWindow } from "../lib/launch-without-window";
import { saveReply } from "../lib/save-job";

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
  const ownPages = browser.runtime.getURL("/");
  browser.runtime.onMessage.addListener(
    async (message: unknown, sender) =>
      (await authReply(message, sender, ownPages, auth)) ??
      saveReply(message, sender, ownPages, auth),
  );
});
