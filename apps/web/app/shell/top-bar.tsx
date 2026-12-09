import { Bell, MessageCircle, Search } from "lucide-react";
import { Link } from "react-router";

import { SecondaryButton } from "../components/button";

const icon = { size: 16, "aria-hidden": true } as const;

// Search opens the command palette. The other controls are disabled and say "Coming soon" until
// their APIs exist, so nobody believes
// that something works (for example that automation is paused) when it does not.
export function TopBar({ onSearch }: { onSearch: () => void }) {
  return (
    <header className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2">
      <Link to="/" className="mr-2 text-h2 font-semibold md:hidden">
        CareerOS
      </Link>
      <SecondaryButton onClick={onSearch} aria-keyshortcuts="Meta+K Control+K">
        <Search {...icon} />
        Search
        <kbd className="ml-1 hidden text-caption text-muted lg:inline">⌘K</kbd>
      </SecondaryButton>
      <div className="ml-auto flex flex-wrap items-center gap-2">
        <span className="text-caption text-muted">Coming soon:</span>
        <SecondaryButton disabled aria-label="Notifications">
          <Bell {...icon} />
        </SecondaryButton>
        <SecondaryButton disabled>
          <MessageCircle {...icon} />
          <span className="max-sm:sr-only">Assistant</span>
        </SecondaryButton>
        <button
          type="button"
          role="switch"
          aria-checked={false}
          disabled
          className="inline-flex min-h-11 cursor-not-allowed items-center gap-2 rounded-full px-2 font-medium opacity-50 md:min-h-9"
        >
          <span aria-hidden="true" className="h-5 w-9 rounded-full bg-line-strong p-0.5">
            <span className="block size-4 rounded-full bg-surface" />
          </span>
          Pause automation
        </button>
      </div>
    </header>
  );
}
