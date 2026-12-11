import type { MailMessageOut } from "@careeros/api-client";
import { Link } from "react-router";

import { GREEN_CARD_RIGHTS_URL } from "../../lib/job-labels";
import { certaintyWord } from "../../components/truth-tag";
import { SafeLink } from "../../lib/safe-link";
import { STAGE_LABELS } from "../../lib/stages";
import {
  CATEGORY_LABELS,
  chipsOf,
  documentWarning,
  initials,
  needsYou,
  readFrom,
  shortWhen,
  shownTime,
  understood,
} from "./inbox-words";
import { MovedByMail } from "./moved-by-mail";
import { SuggestionRow } from "./suggestion-row";
import { isFlagged, TriageLine, TriageWhy } from "./triage-line";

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

// Soft avatar colours from the v3 stage tokens, picked by the sender so one sender keeps one colour.
const TONES = ["applied", "screen", "interview", "offer", "saved"] as const;

export function Avatar({ address }: { address: string }) {
  let n = 0;
  for (const ch of address) n = (n * 31 + ch.charCodeAt(0)) % 997;
  const tone = TONES[n % TONES.length];
  return (
    <span
      aria-hidden="true"
      style={{ background: `var(--stage-${tone}-bg)`, color: `var(--stage-${tone})` }}
      className="flex size-10 shrink-0 items-center justify-center rounded-full text-small font-semibold"
    >
      {initials(address)}
    </span>
  );
}

/** One job mail as a list row: who, what, the terms read from it and how sure; the rest on request. */
export function MailCard({
  mail,
  openHref,
  selected = false,
}: {
  mail: MailMessageOut;
  openHref: string;
  selected?: boolean;
}) {
  const app = mail.application;
  return (
    <li
      data-list-item={mail.id}
      className={`relative flex flex-col gap-2 rounded-2xl p-3 transition-colors duration-200 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-focus ${selected ? "bg-primary-soft" : "hover:bg-soft"}`}
    >
      <div className="flex gap-3">
        <Avatar address={mail.from_address} />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex items-baseline justify-between gap-2">
            <span className="truncate font-semibold">
              <bdi>{mail.from_address}</bdi>
            </span>
            <time dateTime={mail.received_at} className="shrink-0 text-small text-muted">
              {shortWhen(mail.received_at)}
            </time>
          </div>
          {/* The link covers the whole row, so the row is one big tap target. */}
          <Link
            to={openHref}
            aria-current={selected ? "true" : undefined}
            className="line-clamp-2 after:absolute after:inset-0 after:content-[''] focus-visible:outline-none"
          >
            <bdi>{mail.subject || "(no subject)"}</bdi>
          </Link>
          <p className="flex flex-wrap items-center gap-2 text-small">
            {chipsOf(mail).map((chip) => (
              <span key={chip} className="rounded-full bg-soft px-2 py-0.5 font-medium">
                {chip}
              </span>
            ))}
            {/* Sorted by rules from the mail: a reading, not the person's own fact. */}
            <span data-truth="fact" className="text-muted">
              {certaintyWord("fact")}
            </span>
          </p>
        </div>
        {needsYou(mail) && (
          <span className="mt-4 size-2 shrink-0 self-end rounded-full bg-primary">
            <span className="sr-only">Needs you</span>
          </span>
        )}
      </div>
      <div className="relative z-10 flex flex-col gap-2 pl-[3.25rem]">
        <TriageLine mail={mail} />
        <TriageWhy mail={mail} />
        <MailWarnings mail={mail} />
        {mail.moved && app && <MovedByMail move={mail.moved} version={app.version} />}
        {!isFlagged(mail) && mail.suggestions.length > 0 && (
          <ul aria-label="Suggestions" className="flex flex-col gap-2">
            {mail.suggestions.map((s) => (
              <SuggestionRow key={s.id} suggestion={s} />
            ))}
          </ul>
        )}
        <details className="text-small">
          <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline md:min-h-8">
            How CareerOS read it
          </summary>
          <div className="flex flex-col gap-1 pb-1">
            <p>
              <span className="font-medium">{CATEGORY_LABELS[mail.category]}</span> ·{" "}
              {shownTime(mail.received_at)}
            </p>
            <p>{understood(mail)}</p>
            {readFrom(mail).length > 0 && (
              // The requirement's words (this mail or an earlier copy of it), as plain text, never an instruction.
              <p className="break-words text-muted">
                Read from this requirement:{" "}
                {readFrom(mail).map((quote, i) => (
                  <span key={quote}>
                    {i > 0 && " · "}“<bdi>{quote}</bdi>”
                  </span>
                ))}
              </p>
            )}
            <p className="text-muted">
              {mail.direction === "sent" ? "To" : "From"} <bdi>{mail.from_address}</bdi>
              {mail.reason && ` · ${mail.reason}`}
              {mail.last_contact_at !== mail.received_at &&
                ` · Last contact ${shownTime(mail.last_contact_at)}`}
            </p>
            {app && <p>Stage: {STAGE_LABELS[app.stage]}</p>}
          </div>
        </details>
      </div>
    </li>
  );
}
