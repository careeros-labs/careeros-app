import { useState } from "react";

const KEY = "careeros.inbox.done";

function load(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(saved) ? saved.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

/** "Done" only hides a mail on this browser (no API changes mail); it stays in Gmail. */
export function useDoneMail() {
  const [done, setDone] = useState<string[]>(load);
  const [last, setLast] = useState<string | null>(null);
  const save = (next: string[]) => {
    setDone(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next.slice(-500)));
    } catch {
      // Storage blocked: Done still works until the page is reloaded.
    }
  };
  return {
    done: new Set(done),
    last,
    markDone: (id: string) => {
      if (done.includes(id)) return;
      save([...done, id]);
      setLast(id);
    },
    undo: () => {
      save(done.filter((id) => id !== last));
      setLast(null);
    },
    clearLast: () => setLast(null),
  };
}
