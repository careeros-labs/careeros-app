import { useRef, useState } from "react";

const WAIT_MS = 300;

/**
 * Text the user types, sent to `commit` once typing pauses (or at once with `commitNow`).
 * When `value` changes from outside (Back, Clear filters) the text follows it.
 */
export function useDebouncedText(value: string, commit: (text: string) => void) {
  const [text, setText] = useState(value);
  const [seen, setSeen] = useState(value);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  // Adjusting state during render is React's way to follow a changed prop; it compares trimmed text so a
  // trailing space the user is still typing is not removed.
  if (value !== seen) {
    setSeen(value);
    if (value !== text.trim()) setText(value);
  }

  function type(next: string) {
    setText(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => commit(next), WAIT_MS);
  }

  function commitNow() {
    clearTimeout(timer.current);
    commit(text);
  }

  return { text, type, commitNow };
}
