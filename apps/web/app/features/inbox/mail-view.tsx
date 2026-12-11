import { ApiError, useGetMailMessage } from "@careeros/api-client";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { Avatar } from "./mail-card";
import { DealFacts } from "./deal-facts";
import { InterviewCard, asksForLink } from "./interview-card";
import { MailWarnings } from "./mail-card";
import { MailLink } from "./mail-link";
import { ReplyDraft } from "./reply-draft";
import { ReplyFull } from "./reply-full";
import { shownTime } from "./inbox-words";
import { TriageLine, TriageOverride, TriageWhy, isFlagged } from "./triage-line";

// Most mail is read again from Gmail when opened, so Gmail's answer decides what can be shown.
const CANNOT_OPEN: Record<string, string> = {
  mail_not_connected:
    "Gmail is not connected (or Google stopped the access). Connect it again in Settings → Mail to open this mail.",
  mail_paused: "Mail reading is paused. Turn it back on in Settings → Mail to open this mail.",
  mail_gone: "This mail is no longer in your Gmail.",
  upstream_unavailable: "Gmail did not answer. Try again in a minute.",
};

/** One mail as plain text: never its HTML, and its addresses are never links. */
export function MailView({
  mailId,
  closeHref,
  onDone,
}: {
  mailId: string;
  closeHref: string;
  onDone: () => void;
}) {
  const mail = useGetMailMessage(mailId);
  let body;
  if (mail.isPending) body = <p className="text-muted">Loading…</p>;
  else if (mail.error instanceof ApiError && CANNOT_OPEN[mail.error.code]) {
    body = <p role="alert">{CANNOT_OPEN[mail.error.code]}</p>;
  } else if (mail.isError) {
    body = <LoadError what="This mail" error={mail.error} onRetry={() => void mail.refetch()} />;
  } else {
    body = (
      <>
        <div className="flex items-center gap-3">
          <Avatar address={mail.data.from_address} />
          <p className="min-w-0 text-small text-muted">
            {mail.data.direction === "sent" ? "To" : "From"}{" "}
            <bdi className="font-semibold text-ink">{mail.data.from_address}</bdi>
            <br />
            {shownTime(mail.data.received_at)}
          </p>
        </div>
        <h2 className="text-h2 font-semibold">
          <bdi>{mail.data.subject || "(no subject)"}</bdi>
        </h2>
        <TriageLine mail={mail.data} />
        <TriageWhy mail={mail.data} />
        <MailWarnings mail={mail.data} />
        {mail.data.end_client_unknown && (
          <p role="note" className="text-small">
            End client not named; ask before any RTR.
          </p>
        )}
        {!isFlagged(mail.data) && <InterviewCard mail={mail.data} />}
        <pre
          aria-label="Mail text"
          className="overflow-auto whitespace-pre-wrap break-words font-sans"
        >
          {mail.data.body}
        </pre>
        <DealFacts mail={mail.data} />
        <div className="flex flex-wrap gap-2">
          {isFlagged(mail.data) ? null : mail.data.application ? (
            <Link
              to="/applications"
              className="btn-main inline-flex min-h-11 items-center justify-center rounded-full px-4 font-medium md:min-h-9"
            >
              See in Applications
            </Link>
          ) : (
            <Link
              to="/jobs/paste"
              className="btn-main inline-flex min-h-11 items-center justify-center rounded-full px-4 font-medium md:min-h-9"
            >
              Track
            </Link>
          )}
          <SecondaryButton onClick={onDone}>Done</SecondaryButton>
        </div>
        <p className="text-small text-muted">
          Nothing is sent. Done hides the mail on this device only; it stays in Gmail. A reply draft
          stays here and you send it from Gmail.
        </p>
        {!asksForLink(mail.data) && <MailLink mail={mail.data} />}
        <TriageOverride mail={mail.data} />
        {!isFlagged(mail.data) && (
          <>
            <ReplyDraft key={mail.data.id} mail={mail.data} />
            <ReplyFull key={`full-${mail.data.id}`} mail={mail.data} />
          </>
        )}
      </>
    );
  }
  return (
    <section
      aria-label="Open mail"
      className="flex flex-col gap-3 rounded-card border border-line p-4"
    >
      <Link
        to={closeHref}
        className="inline-flex min-h-11 items-center self-start text-small underline md:hidden"
      >
        Back to the list
      </Link>
      {body}
    </section>
  );
}
