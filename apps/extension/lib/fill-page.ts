import {
  applySwitches,
  atsOf,
  planFill,
  readForm,
  type DetectContext,
  type FieldSwitches,
  type FillStep,
  type ProfileSnapshot,
  uploadShowsFile,
} from "@careeros/fill-core";
import type { ResumeFile } from "./fill-snapshot";

export type PlannedField = { step: FillStep; elements: HTMLElement[] };

/** False for fields a person cannot see: hidden, aria-hidden, no size or off the page (bot traps). */
export function isVisible(el: HTMLElement): boolean {
  if (el.closest("[hidden], [aria-hidden='true']")) return false;
  const view = el.ownerDocument.defaultView;
  for (let node: HTMLElement | null = el; node; node = node.parentElement) {
    const style = view?.getComputedStyle(node);
    if (style?.display === "none" || style?.visibility === "hidden") return false;
  }
  const box = el.getBoundingClientRect();
  const scrollX = view?.scrollX ?? 0;
  const scrollY = view?.scrollY ?? 0;
  return box.width > 0 && box.height > 0 && box.right + scrollX > 0 && box.bottom + scrollY > 0;
}

/**
 * `url` is the page's address: a known ATS (CO-APP-14) has its own field names read first;
 * `maps` is the question map: yours (`confirmed`) before them, other people's (`shared`) after.
 */
export function planPage(
  doc: Document,
  profile: ProfileSnapshot,
  switches: FieldSwitches = {},
  url: string = doc.URL,
  maps: Pick<DetectContext, "confirmed" | "shared"> = {},
): PlannedField[] {
  const found = readForm(doc).filter((item) => item.elements.some(isVisible));
  const steps = applySwitches(
    planFill(
      found.map((item) => item.field),
      profile,
      { ...maps, ats: atsOf(url) },
    ),
    switches,
  );
  return steps.map((step, i) => ({ step, elements: found[i]?.elements ?? [] }));
}

/** Types the Sure answers into the page. It sets values only; it never clicks or submits anything. */
export function fillSure(plan: PlannedField[]): number {
  let filled = 0;
  for (const { step, elements } of plan) {
    if (step.confidence !== "Sure" || step.value === null || step.field.type === "file") continue;
    const target =
      step.field.type === "radio"
        ? elements[step.field.options?.indexOf(step.value) ?? -1]
        : elements[0];
    if (target && isEmpty(target) && setAnswer(target, step.value)) filled += 1;
  }
  return filled;
}

/** Sets one answer the person picked from a Check row's choices (CO-UX-15). */
export function fillChoice({ step, elements }: PlannedField, option: string): boolean {
  const target =
    step.field.type === "radio" ? elements[step.field.options?.indexOf(option) ?? -1] : elements[0];
  return !!target && isEmpty(target) && setAnswer(target, option);
}

/** The planned resume file inputs, whether or not there is a file to attach. */
export const resumeInputs = (plan: PlannedField[]): HTMLInputElement[] =>
  plan.flatMap(({ step, elements }) => {
    const input = elements[0];
    return step.key === "resume" && step.field.type === "file" && input instanceof HTMLInputElement
      ? [input]
      : [];
  });

/**
 * Attaches the resume to the empty resume file inputs and checks the page shows the file name.
 * Returns one plain sentence for the panel, or "" when the form has no resume input. It sets the
 * file only; it never clicks anything, and never replaces a file the person chose.
 */
export async function attachResume(plan: PlannedField[], resume?: ResumeFile): Promise<string> {
  const inputs = resumeInputs(plan);
  if (inputs.length === 0) return "";
  if (!resume) return "No resume to attach: upload one in CareerOS (Me).";
  const messages: string[] = [];
  for (const input of inputs) {
    if (input.files?.length) {
      messages.push("A resume is already attached: left as it is.");
      continue;
    }
    const bytes = Uint8Array.from(atob(resume.base64), (c) => c.charCodeAt(0));
    const data = new DataTransfer();
    data.items.add(new File([bytes], resume.name, { type: resume.type }));
    input.files = data.files;
    for (const type of ["input", "change"]) input.dispatchEvent(new Event(type, { bubbles: true }));
    // Pages like React ones show the name a moment after the change event.
    await new Promise((done) => setTimeout(done, 300));
    messages.push(
      uploadShowsFile(input, resume.name)
        ? `Attached ${resume.name}.`
        : `Attached ${resume.name}, but the page does not show its name: check it.`,
    );
  }
  return messages.join(" ");
}

function isEmpty(el: HTMLElement): boolean {
  if (el instanceof HTMLSelectElement) return el.selectedIndex <= 0;
  if (el instanceof HTMLInputElement && el.type === "radio") return !el.checked;
  return !(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) || !el.value.trim();
}

// Adapted from Job Hunter extension/fill.js: the native value setter, so React and Angular forms see the change.
function setAnswer(el: HTMLElement, value: string): boolean {
  if (el instanceof HTMLSelectElement) {
    const option = [...el.options].find((o) => o.text === value);
    if (!option) return false;
    setNative(el, "value", option.value);
  } else if (el instanceof HTMLInputElement && el.type === "radio") {
    setNative(el, "checked", true);
  } else if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    setNative(el, "value", value);
  } else {
    return false;
  }
  for (const type of ["input", "change"]) el.dispatchEvent(new Event(type, { bubbles: true }));
  return true;
}

function setNative(el: HTMLElement, property: "value" | "checked", value: string | boolean) {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), property)?.set?.call(el, value);
}
