import { browser } from "wxt/browser";
import { defineBackground } from "wxt/utils/define-background";
import { authReply } from "../lib/auth";

export default defineBackground(() => {
  browser.runtime.onMessage.addListener((message: unknown, sender) =>
    authReply(message, sender, browser.runtime.id),
  );
});
