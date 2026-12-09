import { useSyncExternalStore } from "react";

// Remembered per device; a blocked storage (private window) still folds, just not across reloads.
const KEY = "careeros.sidebar-folded";
const listeners = new Set<() => void>();

function stored(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

let folded = typeof window === "undefined" ? false : stored();

export function toggleSidebar() {
  folded = !folded;
  try {
    localStorage.setItem(KEY, folded ? "1" : "0");
  } catch {
    // Not remembered; the fold still works for this visit.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useSidebarFolded(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => folded,
    () => false,
  );
}
