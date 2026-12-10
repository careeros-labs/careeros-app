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
import { CATEGORIES, CATEGORY_LABELS, GROUPS, groupOf, isCategory } from "./inbox-words";
import { MailCard } from "./mail-card";
import { MailView } from "./mail-view";
import { OutboxList } from "./outbox-list";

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
  const cards = (items: typeof mails.data.items) =>
    items.map((mail) => <MailCard key={mail.id} mail={mail} openHref={hrefFor(mail.id)} />);
  if (category) {
    return (
      <ul aria-label="Job mail" className="flex flex-col gap-3">
        {cards(mails.data.items)}
      </ul>
    );
  }
  // "All": calm groups, newest first inside each; a group with no mail is not shown.
  return (
    <div className="flex flex-col gap-6">
      {GROUPS.map(([group, label]) => {
        const items = mails.data.items.filter((mail) => groupOf(mail) === group);
        return (
          items.length > 0 && (
            <section key={group} aria-label={label} className="flex flex-col gap-1">
              <h2 className="text-small font-semibold">{label}</h2>
              <ul className="flex flex-col gap-3">{cards(items)}</ul>
            </section>
          )
        );
      })}
    </div>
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
        {status.data.auto_replies.allowed && <OutboxList />}
        {/* One row that scrolls sideways on a phone, so the first mail stays near the top; each
            chip is a button, so Tab reaches every one. py-1 keeps focus rings unclipped. */}
        <fieldset className="mb-2 flex min-w-0 gap-2 overflow-x-auto py-1 *:shrink-0">
          <legend className="sr-only">Show</legend>
          <Chip
            kind="choice"
            large
            selected={category === null}
            onClick={() => setUrl(withParams({ category: null }))}
          >
            All
          </Chip>
          {CATEGORIES.filter((value) => counts.has(value)).map((value) => (
            <Chip
              kind="choice"
              large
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
      {/* On a phone the purpose line is hidden, so the first mail starts well under 250 px.
          shortcut: a class here, as the shell's PageHeader has no phone option yet; use it once it has. */}
      <div className="max-md:[&_h1+p]:hidden">
        <PageHeader title={inbox.label} purpose={inbox.purpose} />
      </div>
      {body}
    </>
  );
}
