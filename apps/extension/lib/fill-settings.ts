import {
  isProfileKey,
  PROFILE_LABELS,
  type FieldSwitch,
  type FieldSwitches,
} from "@careeros/fill-core";

const CHOICES: Record<FieldSwitch, string> = {
  fill: "Fill automatically",
  ask: "Always ask me",
  never: "Never fill",
};

/** browser.runtime.sendMessage: the worker keeps the switches on the API, never in Chrome storage. */
type Send = (message: object) => Promise<unknown>;

const isChoice = (value: unknown): value is FieldSwitch =>
  typeof value === "string" && Object.hasOwn(CHOICES, value);

/** Stored data is checked again on read: unknown fields and choices are dropped. */
export function parseSwitches(raw: unknown): FieldSwitches {
  const switches: FieldSwitches = {};
  if (typeof raw !== "object" || raw === null) return switches;
  for (const [key, value] of Object.entries(raw)) {
    if (isProfileKey(key) && isChoice(value)) switches[key] = value;
  }
  return switches;
}

export async function loadSwitches(send: Send): Promise<FieldSwitches> {
  const answer = await send({ type: "fill-switches" });
  if (typeof answer !== "object" || answer === null || !("switches" in answer))
    throw new Error("no switches");
  return parseSwitches(answer.switches);
}

/** True when the API saved them. */
export async function saveSwitches(send: Send, switches: FieldSwitches): Promise<boolean> {
  const answer = await send({ type: "fill-switches", switches });
  return typeof answer === "object" && answer !== null && "ok" in answer && answer.ok === true;
}

/** One labelled choice per profile field. Blocked fields (passwords, legal) are not profile fields. */
export function showSettings(
  box: HTMLElement,
  switches: FieldSwitches,
  onChange: (next: FieldSwitches) => void,
): void {
  const doc = box.ownerDocument;
  let current = { ...switches };
  const rows = Object.keys(PROFILE_LABELS)
    .filter(isProfileKey)
    .map((key) => {
      const row = doc.createElement("p");
      const label = doc.createElement("label");
      label.htmlFor = `switch-${key}`;
      label.textContent = PROFILE_LABELS[key];
      const select = doc.createElement("select");
      select.id = `switch-${key}`;
      select.name = key;
      for (const [value, text] of Object.entries(CHOICES)) {
        const option = doc.createElement("option");
        option.value = value;
        option.textContent = text;
        select.add(option);
      }
      select.value = current[key] ?? "fill";
      select.addEventListener("change", () => {
        if (!isChoice(select.value)) return;
        current = { ...current, [key]: select.value };
        onChange(current);
      });
      row.append(label, select);
      return row;
    });
  box.replaceChildren(...rows);
}
