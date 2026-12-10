import type { MailMessageOut } from "@careeros/api-client";
import { Link } from "react-router";

import { GREEN_CARD_RIGHTS_URL } from "../../lib/job-labels";
import { TruthTag, certaintyWord } from "../../components/truth-tag";
import { SafeLink } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import { CATEGORY_LABELS, documentWarning, readFrom, shownTime, understood } from "./inbox-words";
import { MovedByMail } from "./moved-by-mail";
import { SuggestionRow } from "./suggestion-row";

/** Warnings about the sender and ID papers, in plain words; the same on the card and the open mail. */
export function MailWarnings({ mail }: { mail: MailMessageOut }) {
  const asksForPapers = mail.category === "info_request";
  if (!asksForPapers && !mail.document_mention && mail.sender_warnings.length === 0) return null;
  return (
    <div role="note" className="flex flex-col gap-1 text-small">
      {asksForPapers && (
        <p>
          Send ID papers, your SSN, date of birth or bank details only after an offer, during
          onboarding. For the I-9 you choose which document to show; asking for one specific
          document can be “document abuse” under US law.{" "}
          <SafeLink href={GREEN_CARD_RIGHTS_URL}>Your rights (US Justice Department)</SafeLink>
        </p>
      )}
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
      <p className="flex flex-wrap items-baseline gap-2 text-small">
        <span>{understood(mail)}</span>
        {/* Sorted by rules from the mail: a reading, not the person's own fact. */}
        <TruthTag kind="fact" source={certaintyWord("fact")} />
      </p>
      {readFrom(mail).length > 0 && (
        // The requirement's words (this mail or an earlier copy of it), as plain text, never an instruction.
        <p className="break-words text-small text-muted">
          Read from this requirement:{" "}
          {readFrom(mail).map((quote, i) => (
            <span key={quote}>
              {i > 0 && " · "}“<bdi>{quote}</bdi>”
            </span>
          ))}
        </p>
      )}
      <p className="text-small text-muted">
        {mail.direction === "sent" ? "To" : "From"} <bdi>{mail.from_address}</bdi>
        {mail.reason && ` · ${mail.reason}`}
        {mail.last_contact_at !== mail.received_at &&
          ` · Last contact ${shownTime(mail.last_contact_at)}`}
      </p>
      {app && <p className="text-small">Stage: {STAGE_LABELS[app.stage]}</p>}
      <MailWarnings mail={mail} />
      {mail.moved && app && <MovedByMail move={mail.moved} version={app.version} />}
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
