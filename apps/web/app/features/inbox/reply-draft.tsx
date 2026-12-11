import {
  ApiError,
  type MailMessageOut,
  useDraftMailReply,
  useGetMailStatus,
  useSaveMailReplyToGmail,
} from "@careeros/api-client";
import { useRef, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { SafeLink } from "../../lib/safe-link";
import { errorCode } from "../auth/query-client";
import { RtrHolders } from "./rtr-holders";

// CareerOS offers a reply draft only for these; the server decides again on every request.
const DRAFTED = new Set<MailMessageOut["category"]>(["recruiter_outreach", "interview"]);

function refusal(error: unknown): string {
  const details = error instanceof ApiError ? error.details : undefined;
  if (details && typeof details === "object" && "reason" in details) {
    if (typeof details.reason === "string") return `No reply draft: ${details.reason}`;
  }
  return "The draft could not be made. Try again.";
}

function notSaved(error: unknown): string {
  if (errorCode(error) === "draft_not_allowed") return refusal(error);
  if (errorCode(error) === "mail_scope_missing") {
    return "Turn on Save reply drafts to Gmail in Settings first.";
  }
  if (errorCode(error) === "rate_limited") return "Too many drafts today. Try again tomorrow.";
  return "The draft could not be saved to Gmail. Try again, or copy it.";
}

function noDraftReason(mail: MailMessageOut): string | null {
  if (mail.document_mention) {
    return `No reply draft: this mail mentions your ${mail.document_mention}. Answer it yourself.`;
  }
  if (mail.sender_warnings.length > 0) {
    return "No reply draft: check who sent this first, and answer it yourself.";
  }
  return null;
}

/** A reply to copy, built by CareerOS from what the person saved. CareerOS never sends it. */
export function ReplyDraft({ mail }: { mail: MailMessageOut }) {
  const [notInterested, setNotInterested] = useState(false);
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  const reply = useRef<HTMLTextAreaElement>(null);
  const draft = useDraftMailReply();
  const toGmail = useSaveMailReplyToGmail();
  // isPending shows only after a render; a quick second click must not make a second draft.
  const saving = useRef(false);
  const status = useGetMailStatus();
  if (!DRAFTED.has(mail.category)) return null;
  const reason = noDraftReason(mail);
  if (reason) return <p className="text-small">{reason}</p>;

  const copy = () => {
    navigator.clipboard.writeText(reply.current?.value ?? "").then(
      () => setCopied("yes"),
      () => setCopied("failed"),
    );
  };
  return (
    <section aria-label="Reply draft" className="flex flex-col gap-2 rounded-card bg-soft p-3">
      <Checkbox label="I am not interested" checked={notInterested} onChange={setNotInterested} />
      <PrimaryButton
        busy={draft.isPending}
        onClick={() => {
          setCopied(null);
          toGmail.reset();
          draft.mutate({ mailId: mail.id, data: { interested: !notInterested } });
        }}
      >
        Draft a reply
      </PrimaryButton>
      {draft.isError && (
        <p role="alert" className="text-small text-danger">
          {refusal(draft.error)}
        </p>
      )}
      {draft.data && (
        <>
          <RtrHolders holders={draft.data.rtr_holders ?? []} />
          {/* No send API: this stays a draft the person copies into Gmail. */}
          <p className="text-small font-semibold">Draft · not sent</p>
          <label className="flex flex-col gap-1">
            Your reply (check every line and fill each “[please fill: …]”; CareerOS never sends it)
            <textarea
              key={draft.data.text}
              ref={reply}
              defaultValue={draft.data.text}
              rows={10}
              className="rounded-xl border border-line-strong bg-surface px-3 py-2 font-sans"
            />
          </label>
          {draft.data.hints.length > 0 && (
            <div className="text-small">
              <p>For you only (not in the draft):</p>
              <ul className="list-disc pl-5">
                {draft.data.hints.map((hint) => (
                  <li key={hint.text}>{hint.text}</li>
                ))}
              </ul>
            </div>
          )}
          {draft.data.used.length > 0 && (
            <div className="text-small text-muted">
              <p>Filled in from:</p>
              <ul className="list-disc pl-5">
                {draft.data.used.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex flex-wrap gap-3">
            <SecondaryButton onClick={copy}>Copy</SecondaryButton>
            {status.data?.drafts_enabled && (
              <SecondaryButton
                disabled={toGmail.isPending}
                onClick={() => {
                  if (saving.current) return;
                  saving.current = true;
                  toGmail.mutate(
                    { mailId: mail.id, data: { text: reply.current?.value ?? "" } },
                    {
                      onSettled: () => {
                        saving.current = false;
                      },
                    },
                  );
                }}
              >
                Save to Gmail Drafts
              </SecondaryButton>
            )}
          </div>
          {toGmail.data && (
            <output className="text-small">
              Saved in your Gmail Drafts. Check it there and press Send yourself; CareerOS never
              sends. <SafeLink href={toGmail.data.open_url}>Open Gmail drafts</SafeLink>
            </output>
          )}
          {toGmail.isError && (
            <p role="alert" className="text-small text-danger">
              {notSaved(toGmail.error)}
            </p>
          )}
          {copied && (
            <output className="text-small">
              {copied === "yes"
                ? "Copied. Paste it into your reply in Gmail."
                : "Copy did not work: select the text and copy it yourself."}
            </output>
          )}
        </>
      )}
    </section>
  );
}
