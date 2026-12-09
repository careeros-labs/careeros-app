import { Bell, MessageCircle, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../components/button";

const icon = { size: 16, "aria-hidden": true } as const;

// shortcut: search, notifications, the assistant and the pause switch only look right for now;
// each gets its action when its API exists.
export function TopBar() {
  const [paused, setPaused] = useState(false);
  return (
    <header className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2">
      <Link to="/" className="mr-2 text-h2 font-semibold md:hidden">
        CareerOS
      </Link>
      <SecondaryButton>
        <Search {...icon} />
        Search
        <kbd className="ml-1 hidden text-caption text-muted lg:inline">⌘K</kbd>
      </SecondaryButton>
      <div className="ml-auto flex items-center gap-2">
        <SecondaryButton aria-label="Notifications">
          <Bell {...icon} />
        </SecondaryButton>
        <SecondaryButton>
          <MessageCircle {...icon} />
          <span className="max-sm:sr-only">Assistant</span>
        </SecondaryButton>
        <button
          type="button"
          role="switch"
          aria-checked={paused}
          onClick={() => setPaused(!paused)}
          className="inline-flex min-h-9 items-center gap-2 rounded-full px-2 font-medium hover:bg-soft"
        >
          <span
            aria-hidden="true"
            className={`h-5 w-9 rounded-full p-0.5 ${paused ? "bg-primary" : "bg-line-strong"}`}
          >
            <span
              className={`block size-4 rounded-full bg-surface ${paused ? "translate-x-4" : ""}`}
            />
          </span>
          Pause automation
        </button>
      </div>
    </header>
  );
}
