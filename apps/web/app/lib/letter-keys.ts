import { useSyncExternalStore } from "react";

// Single-letter shortcuts (J / K, O, S, A, E and G then a letter) can be turned off (WCAG 2.1.4).
// Remembered per device, like the theme. Cmd+K and Cmd+B are not single letters, so they always work.
const KEY = "careeros.letter-keys";
const listeners = new Set<() => void>();
// Used only when the browser keeps no storage, so the choice still holds for this visit.
let remembered = true;

export function letterKeysOn(): boolean {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return remembered;
  }
}

export function setLetterKeys(on: boolean) {
  remembered = on;
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    // Not remembered after this visit.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useLetterKeys(): boolean {
  return useSyncExternalStore(subscribe, letterKeysOn, () => true);
}
