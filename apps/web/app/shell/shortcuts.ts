import { letterKeysOn } from "../lib/letter-keys";

type Actions = {
  openPalette: () => void;
  foldSidebar: () => void;
  openHelp: () => void;
  openAssistant: () => void;
  go: (path: string) => void;
};

const GO_TO: Record<string, string> = { t: "/", j: "/jobs", a: "/applications", m: "/me" };
const SEQUENCE_MS = 1000;

/** Letter shortcuts and Cmd+B never fire while the user types in a field; Cmd+K does. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** A keydown handler for the app's shortcuts: Cmd/Ctrl+K, Cmd/Ctrl+B, Cmd/Ctrl+J, ?, and G then T/J/A/M. */
export function createShortcuts(actions: Actions, now: () => number = Date.now) {
  let gPressedAt = Number.NEGATIVE_INFINITY;
  return (event: KeyboardEvent) => {
    const key = event.key.toLowerCase();
    const typing = isTyping(event.target);
    if (event.metaKey || event.ctrlKey) {
      // With Shift or Alt it is the browser's (Cmd+Shift+B shows the bookmarks bar).
      if (event.shiftKey || event.altKey) return;
      if (key === "k") actions.openPalette();
      else if (key === "b" && !typing) actions.foldSidebar();
      else if (key === "j" && !typing) actions.openAssistant();
      else return;
      event.preventDefault();
      return;
    }
    if (typing || event.altKey || !letterKeysOn()) return;
    // Not over another dialog (the palette, Add a job), which owns the keys.
    if (key === "?" && !document.querySelector("dialog[open]")) {
      actions.openHelp();
      event.preventDefault();
      return;
    }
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
  ["⌘ J or Ctrl J", "Ask the CareerOS Assistant"],
  ["G then T", "Go to Today"],
  ["G then J", "Go to Jobs"],
  ["G then A", "Go to Applications"],
  ["G then M", "Go to Me"],
  ["J / K", "Next / previous job or application"],
  ["Enter or O", "Open the chosen one"],
  ["S", "Save the chosen job (Jobs)"],
  ["P", "Pass on the chosen job: opens the reasons, then Just pass (Jobs)"],
  ["A", "Mark the chosen saved job Applied (Applications)"],
  [
    "E",
    "Change the chosen application's stage (Applications); show the row's details (Jobs table)",
  ],
  ["X", "Pick the chosen job (Jobs table)"],
  ["V", "Table, or back to cards from the table (Jobs, wide screen)"],
  ["?", "Show this list"],
  ["Esc", "Close this list"],
];
