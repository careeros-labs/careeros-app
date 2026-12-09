import {
  isProfileKey,
  PROFILE_LABELS,
  type FieldSwitch,
  type FieldSwitches,
} from "@careeros/fill-core";

// Only the user's choices are stored here, never page data.
const STORAGE_KEY = "fieldSwitches";
const CHOICES: Record<FieldSwitch, string> = {
  fill: "Fill automatically",
  ask: "Always ask me",
  never: "Never fill",
};

type Store = {
  get(key: string): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
};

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

export async function loadSwitches(store: Store): Promise<FieldSwitches> {
  return parseSwitches((await store.get(STORAGE_KEY))[STORAGE_KEY]);
}

export async function saveSwitches(store: Store, switches: FieldSwitches): Promise<void> {
  await store.set({ [STORAGE_KEY]: switches });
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
