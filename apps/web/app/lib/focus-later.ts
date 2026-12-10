import { type KeyboardEvent, useCallback, useRef, useState } from "react";

// Outside a component, so React calls it once when the element appears, not on every render.
export const focusOnOpen = (element: HTMLElement | null) => element?.focus();

/**
 * When a button swaps itself for something else, the focus has nowhere to go. Call `soon()` before
 * the swap; the element given `ref` takes the focus when it appears.
 */
export function useFocusLater() {
  const armed = useRef(false);
  const ref = useCallback((element: HTMLElement | null) => {
    if (element && armed.current) {
      armed.current = false;
      element.focus();
    }
  }, []);
  const soon = useCallback(() => {
    armed.current = true;
  }, []);
  return { ref, soon };
}

/**
 * A confirmed delete removes the item that holds the focus. Call this while the item is still there:
 * the focus moves to the first control of the next item, else the one before, else to `fallback`
 * (the list's heading, with tabIndex -1). Items are the item's siblings with the same tag.
 */
export function focusAfterRemove(item: Element | null, fallback: HTMLElement | null) {
  const same = (other: Element | null | undefined) =>
    other?.tagName === item?.tagName ? other : null;
  const neighbour = same(item?.nextElementSibling) ?? same(item?.previousElementSibling);
  const control = neighbour?.querySelector<HTMLElement>("a[href], button, input, select, textarea");
  (control ?? fallback)?.focus();
}

/**
 * A two-click delete: Delete swaps for "Yes, delete" and "Keep it". Give the safe button
 * `focusOnOpen`, the Delete button `askRef`, and both new buttons `keepOnEscape`.
 */
export function useAskFirst() {
  const [asking, setAsking] = useState(false);
  const back = useFocusLater();
  const keep = () => {
    back.soon();
    setAsking(false);
  };
  const keepOnEscape = (event: KeyboardEvent) => {
    if (event.key === "Escape") keep();
  };
  return { asking, ask: () => setAsking(true), keep, keepOnEscape, askRef: back.ref };
}
