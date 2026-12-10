import { useEffect } from "react";

import { letterKeysOn } from "../lib/letter-keys";
import { isTyping } from "./shortcuts";

type ItemAction = (id: string, item: HTMLElement) => void;

const MOVES: Record<string, number> = { j: 1, k: -1 };

function onListKey(event: KeyboardEvent, actions: Record<string, ItemAction>) {
  if (!letterKeysOn() || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey)
    return;
  // An open dialog (the palette, Add a job) owns the keys.
  if (isTyping(event.target) || document.querySelector("dialog[open]")) return;
  // shortcut: one list per page, so the whole page is searched; give the hook a container if a page gets two.
  const items = [...document.querySelectorAll<HTMLElement>("[data-list-item]")];
  const key = event.key.toLowerCase();
  // The chosen item is the focused one; after it opened beside the list, the one marked current.
  let at = items.findIndex((item) => item.contains(document.activeElement));
  if (at === -1) at = items.findIndex((item) => item.querySelector("[aria-current]"));
  const chosen = items[at];
  const action = actions[key];
  const linkIn = (item: HTMLElement | undefined) => item?.querySelector<HTMLElement>("a[href]");
  const move = MOVES[key];
  if (move !== undefined) {
    const next = at === -1 ? 0 : Math.min(Math.max(at + move, 0), items.length - 1);
    linkIn(items[next])?.focus();
  } else if (key === "o" && chosen) {
    linkIn(chosen)?.click();
  } else if (action && chosen) {
    action(chosen.dataset.listItem ?? "", chosen);
  } else return;
  event.preventDefault();
}

/**
 * J / K move through the items marked data-list-item="<id>", O (or Enter on the focused link) opens one,
 * and each other letter in `actions` acts on the chosen item.
 */
export function useListKeys(actions: Record<string, ItemAction> = {}) {
  // Listening to the whole page is an outside system, so an effect is the right place.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => onListKey(event, actions);
    // On window, so it runs after the shell's G-key listener on document and sees when G then J was taken.
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });
}
