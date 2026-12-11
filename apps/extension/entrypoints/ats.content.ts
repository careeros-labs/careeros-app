import { atsOf, questionParts, type FillStep } from "@careeros/fill-core";
import { browser } from "wxt/browser";
import { defineContentScript } from "wxt/utils/define-content-script";
import { ATS_HOSTS } from "../lib/ats-hosts";
import { planPage } from "../lib/fill-page";
import { loadSwitches } from "../lib/fill-settings";
import type { FillMessage } from "../lib/fill-snapshot";
import { showPanel } from "../lib/panel";
import { frameIsShown } from "../lib/visibility";

export default defineContentScript({
  matches: ATS_HOSTS,
  // Forms are often embedded in an iframe on a company's own page; only ATS frames match.
  allFrames: true,
  main() {
    const worker = browser.runtime.getURL("/background.js");
    // Tells the worker this frame has a form we fill, and when the user last clicked into it, so
    // one Fill click fills the frame the user means. The browser adds which frame is asking.
    let lastActive = 0;
    const announce = (event: "ready" | "active") =>
      void browser.runtime.sendMessage({ type: "fill-frame", event }).catch(() => undefined);
    const onActive = () => {
      if (Date.now() - lastActive < 2_000) return;
      lastActive = Date.now();
      announce("active");
    };
    announce("ready");
    document.addEventListener("pointerdown", onActive, true);
    document.addEventListener("focusin", onActive, true);

    browser.runtime.onMessage.addListener((message: unknown, sender) => {
      // Profile values come only from our background worker, once per Fill click, to this exact
      // document; the page itself cannot reach this listener. They live only in this call and
      // the closed panel.
      if (sender.id !== browser.runtime.id || sender.url !== worker) return undefined;
      if (isType(message, "fill-ping")) return Promise.resolve(true);
      if (isType(message, "fill-visible")) return frameIsShown(document);
      const request = fillRequest(message);
      if (!request) return undefined;
      return fill(request);
    });
  },
});

const isType = (message: unknown, type: string) =>
  typeof message === "object" && message !== null && "type" in message && message.type === type;

// Checked again here: the page could have hidden or covered this frame since the worker asked.
async function fill(request: FillMessage) {
  if (!(await frameIsShown(document))) return { hidden: true };
  const switches = await loadSwitches(browser.storage.local);
  const plan = planPage(document, request.profile, switches, document.URL, {
    confirmed: new Map(request.questions),
    shared: new Map(request.shared),
  });
  const ats = atsOf(document.URL);
  // The worker takes the ATS from the browser's address; we send only the question and a key.
  const confirm = async (step: FillStep) => {
    if (!ats || !step.key) return false;
    const { fieldPath, questionHash } = questionParts(step.field);
    const message = {
      type: "fill-confirm",
      field_path: fieldPath,
      question_hash: questionHash,
      answer_key: step.key,
    };
    const answer: unknown = await browser.runtime.sendMessage(message).catch(() => null);
    return typeof answer === "object" && answer !== null && "ok" in answer && answer.ok === true;
  };
  showPanel(
    document,
    plan,
    request.profile,
    request.label,
    ats ? confirm : undefined,
    request.resume,
  );
  return { fields: plan.length };
}

function fillRequest(message: unknown): FillMessage | null {
  if (typeof message !== "object" || message === null) return null;
  // Only our own worker gets here (checked by the caller), so the shape is the one it sends.
  const { type, profile, label, questions, shared, resume } = message as Partial<FillMessage>;
  if (type !== "fill-page" || typeof profile !== "object" || profile === null) return null;
  return { type, profile, label, questions, shared, resume };
}
