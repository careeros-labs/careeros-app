import { useSyncExternalStore } from "react";

import { DEFAULT_GAP, type Gap } from "./rates";

// Saved per device for now; it moves to the user's settings when the API has a place for it.
const KEY = "careeros.rate-gap";
const listeners = new Set<() => void>();

function valid(min: number, max: number): boolean {
  return [min, max].every((n) => Number.isInteger(n) && n >= 0 && n <= 50) && min <= max;
}

function load(): Gap {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (value && typeof value === "object" && "min" in value && "max" in value) {
      const { min, max } = value;
      if (typeof min === "number" && typeof max === "number" && valid(min, max))
        return { min, max };
    }
  } catch {
    // Unreadable or blocked storage: use the default.
  }
  return DEFAULT_GAP;
}

let gap = typeof window === "undefined" ? DEFAULT_GAP : load();

export function storedGap(): Gap {
  return gap;
}

/** The two typed numbers as a range, or the plain-words reason they are not one. */
export function readGap(minText: string, maxText: string): { gap: Gap } | { error: string } {
  const [min, max] = [minText, maxText].map((t) => (/^\d+$/.test(t.trim()) ? Number(t) : -1));
  if (min === undefined || max === undefined || ![min, max].every((n) => n >= 0 && n <= 50)) {
    return { error: "Use whole numbers from 0 to 50." };
  }
  if (min > max) return { error: "The first number must not be bigger than the second." };
  return { gap: { min, max } };
}

function store(next: Gap, saved: string | null) {
  gap = next;
  try {
    if (saved === null) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, saved);
  } catch {
    // Not remembered; the new range still applies for this visit.
  }
  for (const listener of listeners) listener();
}

export function saveGap(next: Gap) {
  store(next, JSON.stringify(next));
}

export function resetGap() {
  store(DEFAULT_GAP, null);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useGap(): Gap {
  return useSyncExternalStore(subscribe, storedGap, () => DEFAULT_GAP);
}
