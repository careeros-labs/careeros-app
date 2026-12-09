import { useGetMailMessage } from "@careeros/api-client";
import { Link } from "react-router";

import { LoadError } from "../../lib/load-error";
import { MailWarnings } from "./mail-card";
import { shownTime } from "./inbox-words";

/** One mail as plain text: never its HTML, and its addresses are never links. */
export function MailView({ mailId, closeHref }: { mailId: string; closeHref: string }) {
  const mail = useGetMailMessage(mailId);
  let body;
  if (mail.isPending) body = <p className="text-muted">Loading…</p>;
  else if (mail.isError) {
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
        <pre
          aria-label="Mail text"
          className="overflow-auto whitespace-pre-wrap break-words font-sans"
        >
          {mail.data.body}
        </pre>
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
