import { type KeyboardEvent, type Ref, type SyntheticEvent, useId, useState } from "react";
import { useNavigate } from "react-router";

import { recentJobs } from "../lib/recent-jobs";
import { PLACES } from "./places";
import { SHORTCUT_LIST } from "./shortcuts";

const PAGE_UNDER: Record<string, string> = { "saved-searches": "Jobs", autopilot: "Settings" };

type Item = { key: string; label: string; hint?: string; to: string };

function itemsFor(query: string): Item[] {
  const text = query.trim();
  const matches = (label: string) => label.toLowerCase().includes(text.toLowerCase());
  const search: Item[] = text
    ? [
        {
          key: "search",
          label: `Search jobs for “${text}”`,
          to: `/jobs?${new URLSearchParams({ q: text })}`,
        },
      ]
    : [];
  // Saved searches and Autopilot are pages under a place, listed after the places.
  const places = [...PLACES]
    .sort((a, b) => Number(a.id in PAGE_UNDER) - Number(b.id in PAGE_UNDER))
    .filter((p) => matches(p.label))
    .map((p) => ({
      key: p.id,
      label: p.label,
      hint: PAGE_UNDER[p.id] && `page in ${PAGE_UNDER[p.id]}`,
      to: p.path,
    }));
  const recent = recentJobs()
    .filter((job) => matches(job.title))
    .map((job) => ({
      key: `job-${job.id}`,
      label: job.title,
      hint: "recent job",
      to: `/jobs/${job.id}`,
    }));
  return [...search, ...places, ...recent];
}

function closeFrom(event: SyntheticEvent) {
  event.currentTarget.closest("dialog")?.close();
}

/** Places, recent jobs and job search in one list. A native modal dialog, so focus stays inside it. */
export function CommandPalette({ ref }: { ref: Ref<HTMLDialogElement> }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const id = useId();
  const items = itemsFor(query);
  const current = Math.min(active, items.length - 1);

  function choose(item: Item | undefined, event: SyntheticEvent) {
    if (!item) return;
    closeFrom(event);
    void navigate(item.to);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    const moves: Record<string, number> = { ArrowDown: 1, ArrowUp: -1 };
    const move = moves[event.key];
    if (move !== undefined && items.length > 0) {
      event.preventDefault();
      setActive((current + move + items.length) % items.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(items[current], event);
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeFrom(event);
    }
  }

  return (
    <dialog
      ref={ref}
      aria-label="Command palette"
      onClose={() => {
        setQuery("");
        setActive(0);
      }}
      className="mx-auto mt-[12vh] w-[min(36rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-0 text-ink backdrop:bg-soft/80"
    >
      <div className="flex flex-col gap-3 p-4">
        <input
          type="text"
          role="combobox"
          aria-label="Go to or search"
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-activedescendant={items.length > 0 ? `${id}-${current}` : undefined}
          aria-autocomplete="list"
          autoFocus
          placeholder="Go to a place or search jobs"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
          onKeyDown={onKeyDown}
          className="min-h-11 rounded-full border border-line-strong bg-page px-4"
        />
        {/* The ARIA combobox pattern (a native <select> cannot hold a search box): the input owns the
            keys (arrows, Enter) and points at the active option, so the options need no key handlers. */}
        {/* oxlint-disable jsx-a11y/prefer-tag-over-role, jsx-a11y/click-events-have-key-events */}
        <div
          id={`${id}-list`}
          role="listbox"
          aria-label="Places and jobs"
          className="flex flex-col gap-0.5"
        >
          {items.map((item, index) => (
            <div
              key={item.key}
              id={`${id}-${index}`}
              role="option"
              tabIndex={-1}
              aria-selected={index === current}
              onClick={(event) => choose(item, event)}
              onMouseMove={() => setActive(index)}
              className={`cursor-pointer rounded-full px-4 py-2 ${index === current ? "bg-primary-soft font-medium" : ""}`}
            >
              {item.hint ? `${item.label}, ${item.hint}` : item.label}
            </div>
          ))}
          {items.length === 0 && <p className="px-4 py-2 text-muted">Nothing matches.</p>}
        </div>
        {/* oxlint-enable jsx-a11y/prefer-tag-over-role, jsx-a11y/click-events-have-key-events */}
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
      </div>
    </dialog>
  );
}
