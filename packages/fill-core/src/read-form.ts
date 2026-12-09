import type { FormField } from "./detect";

export type FoundField = { field: FormField; elements: HTMLElement[] };
type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const SKIPPED = new Set(["hidden", "submit", "button", "reset", "image"]);
const textOf = (el: Element | null | undefined) =>
  (el?.textContent ?? "").replace(/\s+/g, " ").trim();

/**
 * Reads the questions of a form: one entry per input, select or textarea, and one per radio group.
 * The page root is passed in, so this module uses no browser globals.
 */
export function readForm(root: ParentNode): FoundField[] {
  const found: FoundField[] = [];
  const radios = new Map<string, FoundField>();
  for (const el of root.querySelectorAll<Control>("input, select, textarea")) {
    const type =
      el.tagName === "SELECT" ? "select" : el.tagName === "TEXTAREA" ? "textarea" : el.type;
    if (el.disabled || SKIPPED.has(type)) continue;
    if (type === "radio") {
      const group = radios.get(el.name) ?? {
        field: { ...describe(el, type), options: [] },
        elements: [],
      };
      if (!radios.has(el.name)) {
        radios.set(el.name, group);
        found.push(group);
      }
      group.elements.push(el);
      group.field.options?.push(labelOf(el) || el.value);
      group.field.hasValue ||= "checked" in el && el.checked;
      continue;
    }
    found.push({ field: describe(el, type), elements: [el] });
  }
  for (const group of radios.values())
    if (!group.field.label) group.field.nearbyText ??= questionNear(group);
  return found;
}

// Some forms put a radio question in a plain div, not a fieldset: climb a few levels to the
// first box with text beyond the options themselves.
function questionNear(group: FoundField): string | undefined {
  let node = group.elements[0]?.parentElement;
  for (let level = 0; node && level < 4; level++, node = node.parentElement) {
    const text = textOf(node);
    const rest = (group.field.options ?? []).reduce(
      (left, option) => left.replace(option, ""),
      text,
    );
    if (rest.trim()) return text.slice(0, 300);
  }
  return undefined;
}

function labelOf(el: Control): string {
  const parts = [...(el.labels ?? [])].map(textOf);
  for (const id of el.getAttribute("aria-labelledby")?.split(/\s+/) ?? [])
    parts.push(textOf(el.ownerDocument.getElementById(id)));
  return parts.filter(Boolean).join(" ");
}

function describe(el: Control, type: string): FormField {
  const box = el.closest("fieldset, [role=group], [role=radiogroup]");
  // For a radio group the question is the legend; each radio's own label is an option.
  const label = type === "radio" ? textOf(box?.querySelector("legend")) : labelOf(el);
  const ariaLabel = el.getAttribute("aria-label") ?? undefined;
  const field: FormField = {
    type,
    label: label || undefined,
    ariaLabel,
    nearbyText: label || ariaLabel ? undefined : textOf(box).slice(0, 300) || undefined,
    placeholder: el.getAttribute("placeholder") ?? undefined,
    name: el.name || undefined,
    id: el.id || undefined,
    autocomplete: el.getAttribute("autocomplete") ?? undefined,
    hasValue: hasValue(el, type),
  };
  if ("options" in el) field.options = [...el.options].map((o) => o.text);
  return field;
}

function hasValue(el: Control, type: string): boolean {
  if ("selectedIndex" in el) return el.selectedIndex > 0;
  if (type === "checkbox" || type === "radio") return "checked" in el && el.checked;
  if (type === "file") return "files" in el && (el.files?.length ?? 0) > 0;
  return el.value.trim() !== "";
}
