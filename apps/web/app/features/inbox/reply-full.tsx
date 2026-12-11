import { ApiError, type MailMessageOut, useDraftMailReply } from "@careeros/api-client";
import { Fragment, useState } from "react";

import { SecondaryButton } from "../../components/button";

const TOKEN = /(\{\w+\})/;

function refusal(error: unknown): string {
  const details = error instanceof ApiError ? error.details : undefined;
  if (details && typeof details === "object" && "reason" in details) {
    if (typeof details.reason === "string") return `No reply draft: ${details.reason}`;
  }
  return "The draft could not be made. Try again.";
}

/** The text with each {name} replaced by what the person typed; an empty one is shown in the warning tone. */
function Filled({ text, values }: { text: string; values: Record<string, string> }) {
  return text.split(TOKEN).map((part, i) => {
    const name = /^\{(\w+)\}$/.exec(part)?.[1];
    if (!name) return <Fragment key={`${i}-${part}`}>{part}</Fragment>;
    const value = values[name]?.trim();
    return value ? (
      <Fragment key={`${i}-${part}`}>{value}</Fragment>
    ) : (
      <mark key={`${i}-${part}`} className="rounded bg-warn-bg px-1 text-warn">
        {part}
      </mark>
    );
  });
}

function fill(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (all, name: string) => values[name]?.trim() || all);
}

/** The whole reply to a vendor requirement, collapsed until opened. Nothing is sent: the person
 * fills each empty {placeholder}, then copies. */
export function ReplyFull({ mail }: { mail: MailMessageOut }) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  const draft = useDraftMailReply();
  if (mail.kind !== "vendor_requirement") return null;
  const full = draft.data?.full;
  const empty = (full?.placeholders ?? []).filter((name) => !values[name]?.trim());

  const toggle = () => {
    setOpen(!open);
    if (!open && !draft.data && !draft.isPending) {
      draft.mutate({ mailId: mail.id, data: { interested: true } });
    }
  };
  const copy = () => {
    if (!full || empty.length > 0) return;
    const all = `Subject: ${fill(full.subject, values)}\n\n${fill(full.text, values)}`;
    navigator.clipboard.writeText(all).then(
      () => setCopied("yes"),
      () => setCopied("failed"),
    );
  };
  return (
    <section aria-label="Full reply draft" className="flex flex-col gap-2 rounded-card bg-soft p-3">
      <SecondaryButton aria-expanded={open} onClick={toggle} busy={draft.isPending}>
        Reply draft
      </SecondaryButton>
      {open && draft.isError && (
        <p role="alert" className="text-small text-danger">
          {refusal(draft.error)}
        </p>
      )}
      {open && draft.data && !full && (
        <p className="text-small">No full reply for this mail: it holds no requirement.</p>
      )}
      {open && full && (
        <>
          <p className="text-small font-semibold">Draft · not sent</p>
          <p className="font-semibold">
            Subject: <Filled text={full.subject} values={values} />
          </p>
          <p aria-label="Draft text" className="whitespace-pre-wrap break-words">
            <Filled text={full.text} values={values} />
          </p>
          {full.placeholders.length > 0 && (
            <div className="flex flex-col gap-2">
              <p className="text-small text-warn">
                Fill every highlighted part before you copy. CareerOS never guesses them.
              </p>
              {full.placeholders.map((name) => (
                <label key={name} className="flex flex-col gap-1 text-small">
                  {name.replaceAll("_", " ")}
                  <input
                    value={values[name] ?? ""}
                    onChange={(e) => setValues({ ...values, [name]: e.target.value })}
                    className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
                  />
                </label>
              ))}
            </div>
          )}
          {full.gaps.length > 0 && (
            <p className="text-small">
              The mail asks for {full.gaps.join(", ")}. You have no confirmed story for it, so the
              draft does not claim it.
            </p>
          )}
          <SecondaryButton aria-disabled={empty.length > 0} onClick={copy}>
            Copy
          </SecondaryButton>
          {empty.length > 0 && (
            <p className="text-small text-muted">Copy waits until every part is filled.</p>
          )}
          {copied && (
            <output className="text-small">
              {copied === "yes"
                ? "Copied. Paste it into your reply in Gmail."
                : "Copy did not work: select the text and copy it yourself."}
            </output>
          )}
          <div className="text-small">
            <p className="font-semibold">Where each line comes from</p>
            <ul className="list-disc pl-5">
              {full.sources.map((s) => (
                <li key={s.line}>
                  {s.line} <span className="text-muted">({s.source})</span>
                  {s.quote && (
                    <q className="block text-muted">
                      <bdi>{s.quote}</bdi>
                    </q>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </section>
  );
}
