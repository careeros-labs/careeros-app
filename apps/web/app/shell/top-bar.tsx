import { Moon, Search, Sparkles, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { Link } from "react-router";

import { setTheme, useTheme } from "../lib/theme";
import { AutopilotPill } from "./autopilot-pill";
import { NotificationBell } from "./notification-bell";

const icon = { size: 16, "aria-hidden": true } as const;

const darkQuery = () =>
  typeof window === "undefined" ? undefined : window.matchMedia?.("(prefers-color-scheme: dark)");
const watchSystem = (onChange: () => void) => {
  const q = darkQuery();
  q?.addEventListener("change", onChange);
  return () => q?.removeEventListener("change", onChange);
};
// Follows the Mac while the page is open, so the icon never goes stale.
const useSystemDark = () =>
  useSyncExternalStore(
    watchSystem,
    () => darkQuery()?.matches ?? false,
    () => false,
  );

// One click flips light and dark; Settings > Appearance still offers "follow the Mac".
function ThemeButton() {
  const theme = useTheme();
  const systemDark = useSystemDark();
  const dark = theme === "dark" || (theme === "system" && systemDark);
  return (
    <button
      type="button"
      aria-label={dark ? "Switch to the light look" : "Switch to the dark look"}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className="grid size-11 shrink-0 place-items-center rounded-full text-muted hover:bg-soft hover:text-ink md:size-9"
    >
      {dark ? <Sun {...icon} /> : <Moon {...icon} />}
    </button>
  );
}

// Search opens the command palette. Every control here works; a control whose API does not exist yet is left out.
// One row, at most 56 px tall on a phone.
export function TopBar({
  onSearch,
  onAssistant,
}: {
  onSearch: () => void;
  onAssistant: () => void;
}) {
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
      <button
        type="button"
        onClick={onAssistant}
        aria-keyshortcuts="Meta+J Control+J"
        className="inline-flex min-h-11 items-center gap-1 rounded-full border border-secondary-border bg-secondary-bg px-3 font-semibold text-secondary-fg hover:bg-soft md:min-h-9 md:px-4"
      >
        <Sparkles {...icon} />
        <span className="max-sm:sr-only">Ask</span>
        <kbd className="ml-1 hidden text-caption text-muted lg:inline">⌘J</kbd>
      </button>
      <div className="ml-auto flex min-w-0 items-center gap-1">
        <NotificationBell />
        <AutopilotPill />
        <ThemeButton />
      </div>
    </header>
  );
}
