import {
  type MailMessageOutCategory,
  useGetAuthOptions,
  useGetMailStatus,
  useListMailMessages,
} from "@careeros/api-client";
import { Link, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { CATEGORIES, CATEGORY_LABELS, isCategory } from "./inbox-words";
import { MailCard } from "./mail-card";
import { MailView } from "./mail-view";

const inbox = placeById("inbox");
// shortcut: shows the newest 100 job mails only; add "Show older" with next_cursor when people
// keep more than that (kept mail stays until the person deletes it).
const SHOWN = 100;

function NotConnected({ canConnect }: { canConnect: boolean }) {
  // can_connect is also false when the server has no Google client; the sign-in options tell which.
  // Until they have loaded, no reason is given.
  const google = useGetAuthOptions().data?.google;
  if (!canConnect) {
    return (
      <p>
        {google === true && "Reading your Gmail is open to a few test users for now. "}
        {google === false && "Reading Gmail is not set up on this server yet. "}
        You can{" "}
        <Link to="/jobs/paste" className="font-medium underline">
          paste a job email
        </Link>{" "}
        instead.
      </p>
    );
  }
  return (
    <p>
      Connect Gmail to see your job mail here. CareerOS only reads it, and keeps only job mail.{" "}
      <Link to="/settings" className="font-medium underline">
        Go to Settings → Mail
      </Link>
    </p>
  );
}

function MailList({
  category,
  hrefFor,
}: {
  category: MailMessageOutCategory | null;
  hrefFor: (id: string) => string;
}) {
  // "All" sends no category: the generated client would send the text "null", which the API refuses.
  const mails = useListMailMessages({ category: category ?? undefined, limit: SHOWN });
  if (mails.isPending) return <p className="text-muted">Loading…</p>;
  if (mails.isError) {
    return (
      <LoadError what="Your job mail" error={mails.error} onRetry={() => void mails.refetch()} />
    );
  }
  if (mails.data.items.length === 0) {
    return (
      <p className="text-muted">
        {category
          ? "No job mail of this kind yet."
          : "No job mail yet. New mail is read every few minutes."}
      </p>
    );
  }
  return (
    <ul aria-label="Job mail" className="flex flex-col gap-3">
      {mails.data.items.map((mail) => (
        <MailCard key={mail.id} mail={mail} openHref={hrefFor(mail.id)} />
      ))}
    </ul>
  );
}

/** Job mail sorted by rules, with what each mail suggests; the person decides every change. */
export function InboxPage() {
  const status = useGetMailStatus();
  const [url, setUrl] = useSearchParams();
  const wanted = url.get("category");
  const category = isCategory(wanted) ? wanted : null;
  const open = url.get("mail");

  function withParams(changes: Record<string, string | null>): string {
    const next = new URLSearchParams(url);
    for (const [name, value] of Object.entries(changes)) {
      if (value === null) next.delete(name);
      else next.set(name, value);
    }
    const query = next.toString();
    return query ? `?${query}` : "?";
  }

  let body;
  if (status.isPending) body = <p className="text-muted">Loading…</p>;
  else if (status.isError) {
    body = <LoadError what="Mail" error={status.error} onRetry={() => void status.refetch()} />;
  } else if (!status.data.connected && status.data.counts.messages === 0) {
    body = <NotConnected canConnect={status.data.can_connect} />;
  } else if (open) {
    body = <MailView mailId={open} closeHref={withParams({ mail: null })} />;
  } else {
    const counts = new Map(status.data.counts.by_category.map((c) => [c.category, c.messages]));
    body = (
      <>
        <fieldset className="mb-4 flex flex-wrap gap-2">
          <legend className="sr-only">Show</legend>
          <Chip
            kind="choice"
            selected={category === null}
            onClick={() => setUrl(withParams({ category: null }))}
          >
            All
          </Chip>
          {CATEGORIES.filter((value) => counts.has(value)).map((value) => (
            <Chip
              kind="choice"
              key={value}
              selected={category === value}
              onClick={() => setUrl(withParams({ category: value }))}
            >
              {CATEGORY_LABELS[value]} ({counts.get(value)})
            </Chip>
          ))}
        </fieldset>
        <MailList category={category} hrefFor={(id) => withParams({ mail: id })} />
      </>
    );
  }
  return (
    <>
      <PageHeader title={inbox.label} purpose={inbox.purpose} />
      {body}
    </>
  );
}
