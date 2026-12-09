import { useSyncExternalStore } from "react";

export type Theme = "system" | "light" | "dark";
const THEMES: Theme[] = ["system", "light", "dark"];
// Remembered per device. app.css reads data-theme on <html>; none means "follow the system".
const KEY = "careeros.theme";
const listeners = new Set<() => void>();

export function storedTheme(): Theme {
  try {
    return THEMES.find((t) => t === localStorage.getItem(KEY)) ?? "system";
  } catch {
    return "system";
  }
}

function apply(theme: Theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

/** Called once before the app starts, so the page never flashes the wrong colours. */
export function applyStoredTheme() {
  apply(storedTheme());
}

export function setTheme(theme: Theme) {
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Not remembered; the colours still change for this visit.
  }
  apply(theme);
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function current(): Theme {
  const set = document.documentElement.dataset.theme;
  return THEMES.find((t) => t === set) ?? "system";
}

export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, current, () => "system");
}
