import { browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { authReply, createAuth } from "../lib/auth";
import { indexedDbKeys } from "../lib/dpop";
import { findFrame, frameKey, frameReply } from "../lib/fill-frames";
import { confirmReply, fillReply, switchesReply } from "../lib/fill-snapshot";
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
    local: browser.storage.local,
    keys: indexedDbKeys(),
  });
  // Frame ids of the ATS frames in each tab (no page or profile data).
  const frames = browser.storage.session;
  const fill = {
    findFrame: (tabId: number) =>
      findFrame(tabId, frames, (tab, documentId) =>
        browser.tabs.sendMessage(tab, { type: "fill-ping" }, { documentId }).then(
          (answer) => answer === true,
          () => false,
        ),
      ),
    checkVisible: (tabId: number, frame: { documentId: string }) =>
      browser.tabs
        .sendMessage(tabId, { type: "fill-visible" }, { documentId: frame.documentId })
        .then(
          (answer) => answer === true,
          () => false,
        ),
    // One message to one exact document, an ATS frame: never broadcast.
    sendToFrame: (tabId: number, frame: { documentId: string }, message: unknown) =>
      browser.tabs.sendMessage(tabId, message, { documentId: frame.documentId }),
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
      (await fillReply(message, sender, ownPages, auth, fill)) ??
      (await switchesReply(message, sender, ownPages, auth)) ??
      (await confirmReply(message, sender, browser.runtime.id, auth)) ??
      frameReply(message, sender, browser.runtime.id, frames),
  );
  browser.tabs.onRemoved.addListener((tabId) => void frames.remove(frameKey(tabId)));
});
