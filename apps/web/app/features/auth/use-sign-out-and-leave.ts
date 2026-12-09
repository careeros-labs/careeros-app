import { useSignOut } from "@careeros/api-client";
import { useNavigate } from "react-router";

import { forgetRecentJobs } from "../../lib/recent-jobs";
import { forgetWelcome } from "../../lib/welcome-memory";
import { errorCode, queryClient } from "./query-client";

/** Signs out, leaves for /sign-in, then empties the cache. A session that already ended counts as signed out. */
export function useSignOutAndLeave() {
  const navigate = useNavigate();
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
    forgetRecentJobs();
    forgetWelcome();
  }

  const failed = signOut.isError && errorCode(signOut.error) !== "unauthenticated";
  return { signOut: () => signOut.mutate(), pending: signOut.isPending, failed };
}
