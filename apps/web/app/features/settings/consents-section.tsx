import { useListConsents } from "@careeros/api-client";
import { Link } from "react-router";

const on = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

/** Read-only: every OK the person gave, newest first, and where one can be withdrawn. */
export function ConsentsSection() {
  const log = useListConsents();
  let body;
  if (log.isPending) body = <p className="text-muted">Loading…</p>;
  else if (log.isError) {
    body = (
      <p role="alert">
        Your consents could not be loaded.{" "}
        <button type="button" onClick={() => void log.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (log.data.items.length === 0) {
    body = <p className="text-muted">No consents recorded yet.</p>;
  } else {
    body = (
      <ul className="flex flex-col gap-3">
        {log.data.items.map((c) => {
          const to = c.grantee === "careeros" ? "CareerOS" : c.grantee;
          return (
            <li key={c.id} className="flex flex-col">
              <span className="font-medium">{c.label}</span>
              <span className="text-muted">
                To {to}
                {c.version && ` · version ${c.version}`} · {on.format(new Date(c.given_at))}
              </span>
              {c.withdraw_path && (
                <Link
                  to={c.withdraw_path}
                  className="inline-flex min-h-11 items-center font-medium text-primary underline"
                >
                  How to withdraw
                  <span className="sr-only">
                    : {c.label}, to {to}
                  </span>
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    );
  }
  return (
    <section aria-labelledby="consents-heading" className="flex flex-col gap-2">
      <h2 id="consents-heading" className="text-h2 font-semibold">
        Your consents
      </h2>
      <p className="text-muted">What you agreed to, which version, and when.</p>
      {body}
    </section>
  );
}
