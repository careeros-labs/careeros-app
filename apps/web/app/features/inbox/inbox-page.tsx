import {
  type MailMessageOut,
  type MailMessageOutCategory,
  useGetAuthOptions,
  useGetMailStatus,
  useListMailMessages,
} from "@careeros/api-client";
import { Link, useNavigate, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { UndoToast } from "../../components/undo-toast";
import { useListKeys } from "../../shell/list-keys";
import { LoadError } from "../../lib/load-error";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import {
  CATEGORIES,
  CATEGORY_LABELS,
  GROUPS,
  TERM_FILTERS,
  afterRemoving,
  groupOf,
  hasTerms,
  isCategory,
  isGroup,
  needsYou,
} from "./inbox-words";
import { ApproveAll } from "./approve-all";
import { MailCard } from "./mail-card";
import { MailView } from "./mail-view";
import { useDoneMail } from "./use-done-mail";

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
  mails,
  selected,
  hrefFor,
  grouped,
}: {
  mails: MailMessageOut[];
  selected: string | null;
  hrefFor: (id: string) => string;
  grouped: boolean;
}) {
  const cards = (items: MailMessageOut[]) =>
    items.map((mail) => (
      <MailCard
        key={mail.id}
        mail={mail}
        openHref={hrefFor(mail.id)}
        selected={mail.id === selected}
      />
    ));
  if (!grouped) {
    return (
      <ul aria-label="Job mail" className="flex flex-col gap-1">
        {cards(mails)}
      </ul>
    );
  }
  // "All": calm groups, newest first inside each; a group with no mail is not shown.
  return (
    <div className="flex flex-col gap-4">
      {GROUPS.map(([group, label]) => {
        const items = mails.filter((mail) => groupOf(mail) === group);
        return (
          items.length > 0 && (
            <section key={group} aria-label={label} className="flex flex-col gap-1">
              <h2 className="px-3 text-small font-semibold text-muted">{label}</h2>
              <ul className="flex flex-col gap-1">{cards(items)}</ul>
            </section>
          )
        );
      })}
    </div>
  );
}

/** The chips, the mail list and the open mail beside it (on a phone: the list, then the mail). */
function Mailbox({
  counts,
  category,
  open,
  withParams,
}: {
  counts: Map<MailMessageOutCategory, number>;
  category: MailMessageOutCategory | null;
  open: string | null;
  withParams: (changes: Record<string, string | null>) => string;
}) {
  const [url] = useSearchParams();
  const needs = url.get("needs") === "1";
  const group = isGroup(url.get("group")) ? url.get("group") : null;
  const terms = TERM_FILTERS.find(([value]) => value === url.get("terms"));
  const navigate = useNavigate();
  const go = (to: string) => void navigate(to);
  const { done, last, markDone, undo, clearLast } = useDoneMail();
  // "All" sends no category: the generated client would send the text "null", which the API refuses.
  const showMuted = useSearchParams()[0].get("muted") === "1";
  const mails = useListMailMessages({
    category: category ?? undefined,
    limit: SHOWN,
    include_muted: showMuted || undefined,
  });
  const mutedCount = mails.data?.muted_count ?? 0;
  const left = mails.data?.items.filter((mail) => !done.has(mail.id)) ?? [];
  // Group and terms are read from the loaded mail (the API filters by category only).
  const shown = left.filter(
    (mail) =>
      (!needs || needsYou(mail)) &&
      (!group || groupOf(mail) === group) &&
      (!terms || hasTerms(mail, terms[2])),
  );

  const finish = (id: string) => {
    if (open === id) {
      const next = afterRemoving(
        shown.map((mail) => mail.id),
        id,
      );
      void navigate(withParams({ mail: next }));
    }
    markDone(id);
  };
  // E marks the chosen mail done (J and K move, as in Jobs).
  useListKeys({ e: (id) => finish(id) });

  let list;
  if (mails.isPending) list = <p className="text-muted">Loading…</p>;
  else if (mails.isError) {
    list = (
      <LoadError what="Your job mail" error={mails.error} onRetry={() => void mails.refetch()} />
    );
  } else if (shown.length === 0) {
    list = (
      <p className="text-muted">
        {needs
          ? "Nothing needs you right now."
          : category || group || terms
            ? "No job mail of this kind yet."
            : "No job mail yet. New mail is read every few minutes."}
      </p>
    );
  } else {
    list = (
      <>
        {needs && <ApproveAll mails={shown} />}
        <MailList
          mails={shown}
          selected={open}
          hrefFor={(id) => withParams({ mail: id })}
          grouped={!category && !needs && !group}
        />
      </>
    );
  }
  return (
    <>
      {/* One row that scrolls sideways on a phone, so the first mail stays near the top; each
          chip is a button, so Tab reaches every one. py-1 keeps focus rings unclipped. */}
      <fieldset
        className={`mb-4 flex min-w-0 gap-2 overflow-x-auto py-1 *:shrink-0 ${open ? "max-md:hidden" : ""}`}
      >
        <legend className="sr-only">Show</legend>
        <Chip
          kind="choice"
          large
          selected={group === null && !needs}
          onClick={() => go(withParams({ group: null, terms: null, needs: null }))}
        >
          All
        </Chip>
        {left.some(needsYou) && (
          <Chip
            kind="choice"
            large
            selected={needs}
            onClick={() => go(withParams({ needs: needs ? null : "1" }))}
          >
            Needs you ({left.filter(needsYou).length})
          </Chip>
        )}
        {GROUPS.map(([value, label]) => {
          const n = left.filter((mail) => groupOf(mail) === value).length;
          return (
            n > 0 && (
              <Chip
                kind="choice"
                large
                key={value}
                selected={group === value}
                onClick={() => go(withParams({ group: value, terms: null, needs: null }))}
              >
                {label} ({n})
              </Chip>
            )
          );
        })}
        {/* C2C or W2 matters most on a requirement, so the chips live inside that group only. */}
        {group === "vendor" &&
          TERM_FILTERS.map(([value, label]) => (
            <Chip
              kind="filter"
              large
              key={value}
              selected={terms?.[0] === value}
              onClick={() => go(withParams({ terms: terms?.[0] === value ? null : value }))}
            >
              {label}
            </Chip>
          ))}
        {(mutedCount > 0 || showMuted) && (
          <Chip
            kind="choice"
            large
            selected={showMuted}
            onClick={() => go(withParams({ muted: showMuted ? null : "1" }))}
          >
            {showMuted ? "Hide muted" : `${mutedCount} muted`}
          </Chip>
        )}
        {/* The kind is the one filter the API does, so it is a select and stays in the address. */}
        <select
          aria-label="Kind"
          value={category ?? ""}
          onChange={(e) => go(withParams({ category: e.target.value || null }))}
          className="ml-auto min-h-11 rounded-full border border-line-strong bg-surface px-3 text-small font-medium"
        >
          <option value="">All kinds</option>
          {CATEGORIES.filter((value) => counts.has(value)).map((value) => (
            <option key={value} value={value}>
              {CATEGORY_LABELS[value]} ({counts.get(value)})
            </option>
          ))}
        </select>
      </fieldset>
      <div className="grid items-start gap-6 md:grid-cols-[minmax(20rem,25rem)_minmax(0,1fr)]">
        {/* The list stays put while the open mail scrolls with the page; a long list scrolls inside. */}
        <div
          className={`min-w-0 rounded-card bg-surface p-2 shadow-sm md:sticky md:top-2 md:max-h-[calc(100dvh-1rem)] md:overflow-y-auto ${open ? "max-md:hidden" : ""}`}
        >
          {list}
        </div>
        {open ? (
          <MailView
            mailId={open}
            closeHref={withParams({ mail: null })}
            onDone={() => finish(open)}
          />
        ) : (
          <p className="max-md:hidden rounded-card bg-surface p-6 text-muted">
            Pick a mail to read it here. J and K move between mails, E hides one on this device.
            Done mail stays in Gmail.
          </p>
        )}
      </div>
      {last && <UndoToast key={last} message="Marked done." onUndo={undo} onExpire={clearLast} />}
    </>
  );
}

/** Job mail sorted by rules, with what each mail suggests; the person decides every change. */
export function InboxPage() {
  const status = useGetMailStatus();
  const [url] = useSearchParams();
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
  } else {
    body = (
      <Mailbox
        counts={new Map(status.data.counts.by_category.map((c) => [c.category, c.messages]))}
        category={category}
        open={open}
        withParams={withParams}
      />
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
