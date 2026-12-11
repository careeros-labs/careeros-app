import {
  PROFILE_LABELS,
  actionWord,
  type FillStep,
  type ProfileSnapshot,
} from "@careeros/fill-core";
import { copyList } from "./copy-list";
import { attachResume, fillChoice, fillSure, resumeInputs, type PlannedField } from "./fill-page";
import type { ResumeFile } from "./fill-snapshot";
import { seenByUser } from "./visibility";

const TAG = "careeros-fill-panel";
const STYLE = `
:host { all: initial; position: fixed; top: 16px; right: 16px; z-index: 2147483647; }
section { width: 320px; max-height: 70vh; overflow: auto; background: #fff; color: #111;
  font: 14px/1.4 system-ui, sans-serif; border: 1px solid #888; border-radius: 8px; padding: 12px; }
li { margin: 4px 0; } b { display: inline-block; min-width: 64px; }
.Sure b { color: #2f5e8c; } .Check b { color: #8a5a00; } .Unknown b { color: #555; }
button { font: inherit; min-height: 32px; margin-right: 8px; }
`;

function el<K extends keyof HTMLElementTagNameMap>(doc: Document, tag: K, text = "") {
  const node = doc.createElement(tag);
  node.textContent = text;
  return node;
}

/**
 * The plan in a small panel; page text is only ever set with textContent. The shadow root is closed,
 * so the job page's scripts cannot read the profile values shown in it; only we hold the root.
 * `label` warns when the profile is a made-up sample (development builds). `onConfirm` saves "this
 * question is my First name" for a Check row (CO-APP-14); it never fills anything.
 */
export function showPanel(
  doc: Document,
  plan: PlannedField[],
  profile: ProfileSnapshot,
  label?: string,
  onConfirm?: (step: FillStep) => Promise<boolean>,
  resume?: ResumeFile,
): ShadowRoot {
  doc.querySelector(TAG)?.remove();
  const host = doc.createElement(TAG);
  const root = host.attachShadow({ mode: "closed" });
  const style = el(doc, "style", STYLE);
  const box = el(doc, "section");
  box.setAttribute("aria-label", "CareerOS fill plan");
  const list = el(doc, "ul");
  const status = el(doc, "p");
  status.setAttribute("role", "status");
  for (const planned of plan) {
    const { step } = planned;
    const row = el(doc, "li");
    row.className = step.confidence;
    const question = step.field.label || step.field.ariaLabel || step.field.name || "Question";
    row.append(
      el(doc, "b", step.confidence),
      ` ${question.slice(0, 80)}: ${step.reason}. ${actionWord(step.confidence).todo}.`,
    );
    for (const option of step.choices ?? []) {
      const pick = el(doc, "button", option);
      pick.addEventListener("click", () => {
        void seenByUser(doc.defaultView, pick).then((seen) => {
          if (!seen) return;
          status.textContent = fillChoice(planned, option)
            ? `Filled: ${option}. Check the page.`
            : "Could not fill that. Choose it on the page.";
        });
      });
      row.append(" ", pick);
    }
    const key = step.key;
    if (onConfirm && step.confidence === "Check" && key) {
      const yes = el(doc, "button", `Yes, this is my ${PROFILE_LABELS[key]}: remember it`);
      yes.addEventListener("click", () => {
        // Like Fill: a hidden or covered frame cannot trick the user into saving a wrong key.
        void seenByUser(doc.defaultView, yes).then(async (seen) => {
          if (!seen) return;
          yes.disabled = true;
          const saved = await onConfirm(step);
          yes.disabled = saved;
          status.textContent = saved
            ? `Saved: next time this question is your ${PROFILE_LABELS[key]}.`
            : "Could not save that. Try again.";
        });
      });
      row.append(" ", yes);
    }
    list.append(row);
  }
  const fill = el(doc, "button", "Fill");
  fill.addEventListener("click", () => {
    // In an embedded form, the button must be fully visible and not covered at the moment of the
    // click, so a hidden or covered frame cannot trick the user into filling it.
    void seenByUser(doc.defaultView, fill).then(async (seen) => {
      if (!seen) {
        status.textContent = "This form is hidden or covered, so CareerOS won't fill it.";
        return;
      }
      const filled = fillSure(plan);
      const fields = filled === 1 ? "field" : "fields";
      const attached = await attachResume(plan, resume);
      status.textContent = `Filled ${filled} ${fields}. ${attached ? `${attached} ` : ""}Check the page, then submit it yourself.`;
    });
  });
  const close = el(doc, "button", "Close");
  close.addEventListener("click", () => host.remove());
  box.append(el(doc, "h2", "Fill this page"));
  if (label) box.append(el(doc, "p", label));
  box.append(list, status);
  if (plan.some(({ step }) => step.confidence === "Sure") || (resume && resumeInputs(plan).length))
    box.append(fill);
  else
    box.append(
      el(doc, "p", "Nothing here is Sure, so nothing is filled. Copy your answers and paste them:"),
      copyList(doc, profile),
    );
  box.append(close);
  root.append(style, box);
  doc.body.append(host);
  return root;
}
