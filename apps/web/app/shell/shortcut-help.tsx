import { type Ref, useId } from "react";

import { SecondaryButton } from "../components/button";
import { SHORTCUT_LIST } from "./shortcuts";

/** The shortcut list; the command palette and the ? dialog both show it. */
export function ShortcutList() {
  const id = useId();
  return (
    <section aria-labelledby={`${id}-keys`} className="border-t border-line pt-3">
      <h2 id={`${id}-keys`} className="mb-2 text-small font-semibold">
        Keyboard shortcuts
      </h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-small">
        {SHORTCUT_LIST.map(([keys, does]) => (
          <div key={keys} className="contents">
            <dt>
              <kbd className="font-sans font-medium">{keys}</kbd>
            </dt>
            <dd className="text-muted">{does}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

/** Opened by the ? key. A native modal dialog: focus stays inside it and Esc closes it. */
export function ShortcutHelp({ ref }: { ref: Ref<HTMLDialogElement> }) {
  return (
    <dialog
      ref={ref}
      aria-label="Keyboard shortcuts"
      className="mx-auto mt-[12vh] w-[min(36rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-soft/80"
    >
      <div className="flex flex-col gap-3 p-4">
        <ShortcutList />
        <SecondaryButton
          autoFocus
          onClick={(event) => event.currentTarget.closest("dialog")?.close()}
        >
          Close
        </SecondaryButton>
      </div>
    </dialog>
  );
}
