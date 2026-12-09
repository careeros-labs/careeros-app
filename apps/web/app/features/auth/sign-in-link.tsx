import { getGetMeQueryKey, verifyEmailSignIn } from "@careeros/api-client";
import { Link, redirect, useLoaderData } from "react-router";

import { AuthPage, pillButton } from "./auth-page";
import { errorCode, queryClient } from "./query-client";

/**
 * Runs once per visit as the route's loader; an effect would run twice in StrictMode,
 * and the second POST would find the link already used.
 */
export async function signInWithLink() {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  // Drop the token from the address bar and history before anything else can see it.
  window.history.replaceState(window.history.state, "", window.location.pathname);
  if (!token) return { problem: "expired" as const };
  try {
    const me = await verifyEmailSignIn({ token });
    // Nothing cached for an earlier user may show to this one.
    queryClient.clear();
    queryClient.setQueryData(getGetMeQueryKey(), me);
    return redirect("/");
  } catch (error) {
    const code = errorCode(error);
    if (code === "magic_link_used_or_expired" || code === "validation_failed") {
      return { problem: "expired" as const };
    }
    return { problem: "unreachable" as const };
  }
}

export function SignInLinkPage() {
  const { problem } = useLoaderData<typeof signInWithLink>();
  return (
    <AuthPage>
      {problem === "expired" ? (
        <>
          <h1 className="text-2xl font-semibold">This link has expired or was already used.</h1>
          <p className="mt-3 text-muted">A link works once, for 15 minutes.</p>
          <Link to="/sign-in" className={`${pillButton} mt-6`}>
            Send a new link
          </Link>
        </>
      ) : (
        <h1 className="text-2xl font-semibold">
          We could not reach CareerOS. Open the link from your email again.
        </h1>
      )}
    </AuthPage>
  );
}
