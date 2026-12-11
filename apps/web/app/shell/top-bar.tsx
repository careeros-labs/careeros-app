import { Search } from "lucide-react";
import { Link } from "react-router";

import { AutopilotPill } from "./autopilot-pill";
import { NotificationBell } from "./notification-bell";

const icon = { size: 16, "aria-hidden": true } as const;

// Search opens the command palette. Every control here works; a control whose API does not exist yet is left out.
// One row, at most 56 px tall on a phone.
export function TopBar({ onSearch }: { onSearch: () => void }) {
  return (
    <header className="relative flex min-h-14 items-center gap-2 border-b border-line px-3 md:px-4">
      <Link to="/" className="mr-1 text-h2 font-semibold md:hidden">
        CareerOS
      </Link>
      <button
        type="button"
        onClick={onSearch}
        aria-keyshortcuts="Meta+K Control+K"
        className="inline-flex min-h-11 items-center gap-1 rounded-full border border-secondary-border bg-secondary-bg px-3 font-semibold text-secondary-fg hover:bg-soft md:min-h-9 md:px-4"
      >
        <Search {...icon} />
        <span className="max-sm:sr-only">Search</span>
        <kbd className="ml-1 hidden text-caption text-muted lg:inline">⌘K</kbd>
      </button>
      <div className="ml-auto flex min-w-0 items-center gap-1">
        <NotificationBell />
        <AutopilotPill />
      </div>
    </header>
  );
}
