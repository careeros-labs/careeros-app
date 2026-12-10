import {
  applySwitches,
  atsOf,
  planFill,
  readForm,
  type DetectContext,
  type FieldSwitches,
  type FillStep,
  type ProfileSnapshot,
} from "@careeros/fill-core";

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
