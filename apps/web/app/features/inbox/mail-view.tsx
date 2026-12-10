import { ApiError, useGetMailMessage } from "@careeros/api-client";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { InterviewCard, asksForLink } from "./interview-card";
import { MailWarnings } from "./mail-card";
import { MailLink } from "./mail-link";
import { ReplyDraft } from "./reply-draft";
import { shownTime } from "./inbox-words";

// Most mail is read again from Gmail when opened, so Gmail's answer decides what can be shown.
const CANNOT_OPEN: Record<string, string> = {
  mail_not_connected:
    "Gmail is not connected (or Google stopped the access). Connect it again in Settings → Mail to open this mail.",
  mail_paused: "Mail reading is paused. Turn it back on in Settings → Mail to open this mail.",
  mail_gone: "This mail is no longer in your Gmail.",
  upstream_unavailable: "Gmail did not answer. Try again in a minute.",
};

/** One mail as plain text: never its HTML, and its addresses are never links. */
export function MailView({ mailId, closeHref }: { mailId: string; closeHref: string }) {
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
        <h2 className="text-h2 font-semibold">
          <bdi>{mail.data.subject || "(no subject)"}</bdi>
        </h2>
        <p className="text-small text-muted">
          From <bdi>{mail.data.from_address}</bdi> · {shownTime(mail.data.received_at)}
        </p>
        <MailWarnings mail={mail.data} />
        {mail.data.end_client_unknown && (
          <p role="note" className="text-small">
            End client not named; ask before any RTR.
          </p>
        )}
        {!asksForLink(mail.data) && <MailLink mail={mail.data} />}
        <InterviewCard mail={mail.data} />
        <pre
          aria-label="Mail text"
          className="overflow-auto whitespace-pre-wrap break-words font-sans"
        >
          {mail.data.body}
        </pre>
        <ReplyDraft key={mail.data.id} mail={mail.data} />
      </>
    );
  }
  return (
    <section
      aria-label="Open mail"
      className="flex flex-col gap-3 rounded-card border border-line p-4"
    >
      <Link to={closeHref} className="self-start text-small underline">
        Back to the list
      </Link>
      {body}
    </section>
  );
}
