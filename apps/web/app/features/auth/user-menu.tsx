import { useGetMe, useSignOut } from "@careeros/api-client";
import { useState } from "react";
import { useNavigate } from "react-router";

import { errorCode, queryClient } from "./query-client";

export function UserMenu() {
  const me = useGetMe();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const signOut = useSignOut({
    mutation: {
      onSuccess: leave,
      onError: (error) => {
        if (errorCode(error) === "unauthenticated") return leave();
      },
    },
  });

  async function leave() {
    // Leave the signed-in pages first, so nothing there asks the API again while the cache empties.
    await navigate("/sign-in?signed-out", { replace: true });
    queryClient.clear();
  }

  if (!me.data) return null;
  const failed = signOut.isError && errorCode(signOut.error) !== "unauthenticated";

  return (
    <div className="relative">
      <button
        type="button"
        popoverTarget="user-menu"
        aria-expanded={open}
        className="min-h-11 max-w-full truncate rounded-full px-4 hover:bg-primary-soft"
      >
        {me.data.name ?? me.data.email}
      </button>
      <div
        id="user-menu"
        popover="auto"
        onToggle={(event) => setOpen(event.newState === "open")}
        className="mb-2 rounded-2xl border border-line bg-surface p-2 text-ink shadow-lg [position-area:top_span-right]"
      >
        <button
          type="button"
          disabled={signOut.isPending}
          onClick={() => signOut.mutate()}
          className="min-h-11 w-full rounded-xl px-4 text-left hover:bg-primary-soft"
        >
          {signOut.isPending ? "Signing out…" : "Sign out"}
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
