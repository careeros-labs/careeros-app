import type { MailMessageOut } from "@careeros/api-client";
import { Link } from "react-router";

import { STAGE_LABELS } from "../../lib/stages";
import { CATEGORY_LABELS, documentWarning, shownTime } from "./inbox-words";
import { SuggestionRow } from "./suggestion-row";

/** Warnings about the sender and ID papers, in plain words; the same on the card and the open mail. */
export function MailWarnings({ mail }: { mail: MailMessageOut }) {
  if (!mail.document_mention && mail.sender_warnings.length === 0) return null;
  return (
    <div role="note" className="flex flex-col gap-1 text-small">
      {mail.document_mention && (
        <p className="font-medium text-danger">{documentWarning(mail.document_mention)}</p>
      )}
      {mail.sender_warnings.length > 0 && (
        <>
          <p className="font-medium">Check the sender before you answer:</p>
          <ul className="list-disc pl-5">
            {mail.sender_warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** One job mail: what it is, why, the application it is about, and what it suggests. */
export function MailCard({ mail, openHref }: { mail: MailMessageOut; openHref: string }) {
  const app = mail.application;
  return (
    <li className="flex flex-col gap-2 rounded-card border border-line p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-small font-medium">{CATEGORY_LABELS[mail.category]}</span>
        <span className="text-small text-muted">{shownTime(mail.received_at)}</span>
      </div>
      <Link to={openHref} className="font-semibold underline">
        <bdi>{mail.subject || "(no subject)"}</bdi>
      </Link>
      <p className="text-small text-muted">
        {mail.direction === "sent" ? "To" : "From"} <bdi>{mail.from_address}</bdi>
        {mail.reason && ` · ${mail.reason}`}
        {mail.last_contact_at !== mail.received_at &&
          ` · Last contact ${shownTime(mail.last_contact_at)}`}
      </p>
      {app && (
        <p className="text-small">
          About: {app.job.title}
          {app.job.company_name && ` at ${app.job.company_name}`} ({STAGE_LABELS[app.stage]})
        </p>
      )}
      <MailWarnings mail={mail} />
      {mail.suggestions.length > 0 && (
        <ul aria-label="Suggestions" className="flex flex-col gap-2">
          {mail.suggestions.map((s) => (
            <SuggestionRow key={s.id} suggestion={s} />
          ))}
        </ul>
      )}
    </li>
  );
}
