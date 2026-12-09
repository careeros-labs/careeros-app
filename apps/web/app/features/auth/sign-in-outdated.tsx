import { useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { useLocation, useNavigate } from "react-router";

import { pillButton } from "./auth-page";

// Set by the shared error handler when a write still answers csrf_failed after one fresh try.
let outdated = false;
const listeners = new Set<() => void>();

function setOutdated(value: boolean) {
  outdated = value;
  for (const listener of listeners) listener();
}

export const markSignInOutdated = () => setOutdated(true);

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** App-wide: one message for every screen, so no Save button needs its own. */
export function SignInOutdated() {
  const show = useSyncExternalStore(
    subscribe,
    () => outdated,
    () => false,
  );
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { pathname, search } = useLocation();
  if (!show) return null;

  // Not sign out: that is a write too, so it would only be refused the same way.
  function signInAgain() {
    queryClient.clear();
    setOutdated(false);
    void navigate(`/sign-in?next=${encodeURIComponent(pathname + search)}`);
  }

  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-3"
    >
      <p>Your sign-in is out of date. Please sign in again.</p>
      <button type="button" onClick={signInAgain} className={pillButton}>
        Sign in again
      </button>
    </div>
  );
}
