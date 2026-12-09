type Actions = { openPalette: () => void; foldSidebar: () => void; go: (path: string) => void };

const GO_TO: Record<string, string> = { t: "/", j: "/jobs", a: "/applications", m: "/me" };
const SEQUENCE_MS = 1000;

/** Shortcuts never fire while the user types in a field. */
function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** A keydown handler for the app's shortcuts: Cmd/Ctrl+K, Cmd/Ctrl+B, and G then T/J/A/M. */
export function createShortcuts(actions: Actions, now: () => number = Date.now) {
  let gPressedAt = Number.NEGATIVE_INFINITY;
  return (event: KeyboardEvent) => {
    if (isTyping(event.target)) return;
    const key = event.key.toLowerCase();
    if (event.metaKey || event.ctrlKey) {
      if (key === "k") actions.openPalette();
      else if (key === "b") actions.foldSidebar();
      else return;
      event.preventDefault();
      return;
    }
    if (event.altKey) return;
    if (key === "g") {
      gPressedAt = now();
      return;
    }
    const path = GO_TO[key];
    const afterG = now() - gPressedAt <= SEQUENCE_MS;
    gPressedAt = Number.NEGATIVE_INFINITY;
    if (path && afterG) {
      event.preventDefault();
      actions.go(path);
    }
  };
}

/** The list shown in the command palette. */
export const SHORTCUT_LIST: [keys: string, does: string][] = [
  ["⌘ K or Ctrl K", "Open this list"],
  ["⌘ B or Ctrl B", "Fold or open the sidebar"],
  ["G then T", "Go to Today"],
  ["G then J", "Go to Jobs"],
  ["G then A", "Go to Applications"],
  ["G then M", "Go to Me"],
  ["Esc", "Close this list"],
];
