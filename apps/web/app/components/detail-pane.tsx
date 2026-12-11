import {
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  useEffect,
  useId,
  useState,
} from "react";
import { Link, useNavigate } from "react-router";

import { letterKeysOn } from "../lib/letter-keys";
import { isTyping } from "../shell/shortcuts";
import { SecondaryButton } from "./button";

// The owner's one detail pattern (design v6): the list slides narrow, the item fills the right.
// It slides in with transform and opacity only; reduced motion shows it at once.
export const SLIDE_IN =
  "transition-[translate,opacity] duration-250 ease-out starting:opacity-0 motion-reduce:transition-none";

type PaneProps = {
  /** The region's name, such as "Application details". */
  label: string;
  /** The open item and the ids of the loaded list, in the order shown. */
  id: string;
  ids: string[];
  /** The address with this item open, or with none open (null). */
  hrefFor: (id: string | null) => string;
  wide: boolean;
  /** "applications" → "Back to applications" on a phone, "Next application" for screen readers. */
  plural: string;
  singular: string;
  children: ReactNode;
};

/** Close or Back, "2 of 11", Prev and Next, J / K and Esc, around one open item. */
export function DetailPane({
  label,
  id,
  ids,
  hrefFor,
  wide,
  plural,
  singular,
  children,
}: PaneProps) {
  const navigate = useNavigate();
  const at = ids.indexOf(id);
  const go = (to: string | null) => void navigate(hrefFor(to));
  const step = (by: number) => {
    const next = ids[at + by];
    if (at >= 0 && next) go(next);
  };
  // J / K move the open item, Esc slides back; never while typing or with a dialog open.
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isTyping(event.target) || document.querySelector("dialog[open]")) return;
      if (event.key === "Escape") return void navigate(hrefFor(null));
      if (!letterKeysOn()) return;
      const key = event.key.toLowerCase();
      if (key === "j" || key === "k") {
        const next = ids[at + (key === "j" ? 1 : -1)];
        if (at >= 0 && next) void navigate(hrefFor(next));
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [ids, at, hrefFor, navigate]);

  return (
    <section
      aria-label={label}
      className={`flex min-w-0 flex-col gap-4 rounded-card bg-surface p-4 shadow-sm md:p-6 ${SLIDE_IN} md:starting:translate-x-6`}
    >
      <div className="flex flex-wrap items-center gap-2 text-small">
        <Link
          to={hrefFor(null)}
          aria-label={wide ? "Close" : undefined}
          // A round button on a wide screen (44 px; app.css makes it 32 px for a mouse), a text link on a phone.
          className={
            wide
              ? "inline-flex min-h-11 min-w-11 items-center justify-center rounded-full border border-line-strong text-primary hover:bg-soft"
              : "inline-flex min-h-11 items-center font-medium text-primary underline"
          }
        >
          {wide ? (
            <span aria-hidden="true" className="text-h2 leading-none">
              ×
            </span>
          ) : (
            `Back to ${plural}`
          )}
        </Link>
        {at >= 0 && (
          <>
            <span className="ml-auto text-muted">
              {at + 1} of {ids.length}
            </span>
            <SecondaryButton onClick={() => step(-1)}>
              Prev<span className="sr-only"> {singular}</span>
            </SecondaryButton>
            <SecondaryButton onClick={() => step(1)}>
              Next<span className="sr-only"> {singular}</span>
            </SecondaryButton>
          </>
        )}
      </div>
      {children}
    </section>
  );
}

/** Tabs as the ARIA pattern: one tab stop, arrow keys, Home and End move between them. */
export function Tabs({
  label,
  tabs,
  initial,
}: {
  label: string;
  tabs: { name: string; panel: ReactNode }[];
  /** The name of the tab to open first (default: the first). */
  initial?: string;
}) {
  const base = useId();
  const [shown, setShown] = useState(0);
  // The wanted tab may only appear after data loads; open it once, then leave the choice to the person.
  const [applied, setApplied] = useState(false);
  const wanted = tabs.findIndex((t) => t.name === initial);
  if (!applied && wanted >= 0) {
    setApplied(true);
    setShown(wanted);
  }
  const tabId = (at: number) => `${base}-tab-${at}`;
  function onKey(event: ReactKeyboardEvent) {
    const to = {
      ArrowRight: (shown + 1) % tabs.length,
      ArrowLeft: (shown - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    setShown(to);
    document.getElementById(tabId(to))?.focus();
  }
  return (
    <div className="flex flex-col gap-3">
      <div
        role="tablist"
        aria-label={label}
        // Wraps on a phone, so no tab name is ever cut off.
        className="flex flex-wrap gap-1 border-b border-line"
      >
        {tabs.map((tab, at) => (
          <button
            key={tab.name}
            id={tabId(at)}
            type="button"
            role="tab"
            aria-selected={shown === at}
            aria-controls={`${base}-panel`}
            tabIndex={shown === at ? 0 : -1}
            onClick={() => setShown(at)}
            onKeyDown={onKey}
            className="-mb-px min-h-11 shrink-0 border-b-2 border-transparent px-3 font-medium text-muted aria-selected:border-primary aria-selected:text-ink"
          >
            {tab.name}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={tabId(shown)}>
        {tabs[shown]?.panel}
      </div>
    </div>
  );
}
