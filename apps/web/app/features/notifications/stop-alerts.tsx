import { useUnsubscribeFromAlerts } from "@careeros/api-client";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";

/** The route's loader: takes the token from the email link and drops it from the address bar at once. */
export function readUnsubscribeToken() {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  window.history.replaceState(window.history.state, "", window.location.pathname);
  return { token };
}

const savedSearches = (
  <Link to="/saved-searches" className="text-primary underline">
    Saved searches
  </Link>
);

// Sends only on the click: link checkers in mail programs open every link, and that must change nothing.
export function StopAlerts({ token }: { token: string | null }) {
  const stop = useUnsubscribeFromAlerts();
  if (!token) {
    return (
      <p>This link is not complete. Sign in and turn alerts off in {savedSearches} instead.</p>
    );
  }
  // The API answers the same for every token, so this never tells whether the link was real.
  if (stop.isSuccess) {
    return (
      <output className="block">
        Done. Alerts are off. You can turn them on again in {savedSearches}. If you still get
        alerts, open {savedSearches} to turn them off.
      </output>
    );
  }
  return (
    <>
      <h1 className="text-2xl font-semibold">Stop all alert emails?</h1>
      <p className="mt-3 text-muted">
        You will get no more new-job emails from your saved searches.
      </p>
      {stop.isError && (
        <p role="alert" className="mt-3">
          That did not work. Check your connection and try again.
        </p>
      )}
      <div className="mt-6">
        <PrimaryButton disabled={stop.isPending} onClick={() => stop.mutate({ data: { token } })}>
          Stop all alert emails
        </PrimaryButton>
      </div>
    </>
  );
}
