import { useGetMe } from "@careeros/api-client";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { setLocale } from "../../lib/locale";
import { AcceptanceScreen } from "./acceptance";
import { errorCode } from "./query-client";

/** Shows its children only to a signed-in user; everyone else goes to /sign-in. */
export function RequireSignIn({ children }: { children: ReactNode }) {
  const me = useGetMe();
  const { pathname, search } = useLocation();

  // First: a failed refetch keeps the old answer in me.data, and a 401 must still win over it.
  if (errorCode(me.error) === "unauthenticated") {
    return <Navigate to={`/sign-in?next=${encodeURIComponent(pathname + search)}`} replace />;
  }
  // Nothing else shows, and nothing else asks the API, until the sign-up questions are answered.
  if (me.data) {
    setLocale(me.data.locale); // before the children render, so their money uses it
    return me.data.needs_acceptance ? <AcceptanceScreen /> : children;
  }
  if (me.isError) {
    return (
      <main className="p-6">
        <p role="alert">We could not check your sign-in.</p>
        <button type="button" onClick={() => void me.refetch()} className="mt-2 underline">
          Try again
        </button>
      </main>
    );
  }
  // Fades in only after 300 ms, so a fast answer never flashes a skeleton.
  return (
    <div
      aria-hidden="true"
      className="m-6 h-40 rounded-3xl bg-line opacity-100 transition-opacity delay-300 starting:opacity-0"
    />
  );
}
