import { useGetMe } from "@careeros/api-client";
import { useId, useState } from "react";

import { useSignOutAndLeave } from "./use-sign-out-and-leave";

export function UserMenu() {
  const me = useGetMe();
  const [open, setOpen] = useState(false);
  // The sidebar and the More page each show a menu, so each needs its own id.
  const menuId = useId();
  const { signOut, pending, failed } = useSignOutAndLeave();

  if (!me.data) return null;

  return (
    <div className="relative">
      <button
        type="button"
        popoverTarget={menuId}
        aria-expanded={open}
        className="min-h-11 max-w-full truncate rounded-full px-4 hover:bg-primary-soft"
      >
        {me.data.name ?? me.data.email}
      </button>
      <div
        id={menuId}
        popover="auto"
        onToggle={(event) => setOpen(event.newState === "open")}
        className="mb-2 rounded-2xl border border-line bg-surface p-2 text-ink shadow-lg [position-area:top_span-right]"
      >
        <button
          type="button"
          disabled={pending}
          onClick={signOut}
          className="min-h-11 w-full rounded-xl px-4 text-left hover:bg-primary-soft"
        >
          {pending ? "Signing out…" : "Sign out"}
        </button>
        {failed && (
          <p role="alert" className="px-4 py-2 text-danger">
            Could not sign out. Try again.
          </p>
        )}
      </div>
    </div>
  );
}
