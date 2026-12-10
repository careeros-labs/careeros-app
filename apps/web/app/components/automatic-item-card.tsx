import { type ReactNode, useId, useState } from "react";

import { PrimaryButton, SecondaryButton } from "./button";
import { certaintyWord, type Truth } from "./truth-tag";
import { useCountdown } from "./use-countdown";

export type Draft = { text: string; facts: { fact: string; from: string }[] };

/** CO-UX-16: whether it can be undone, said before the action: until when, or why not. */
export type UndoInfo =
  | {
      /** Leave out when there is no deadline. */
      until?: string;
      onUndo: () => void;
      /** The button's words ("Undo skip") and accessible name, if not plain "Undo". */
      text?: string;
      name?: string;
      busy?: boolean;
    }
  | { cannot: string };

type Props = {
  /** Only for a message CareerOS sends; any other item leaves it out (no Send). */
  status?: "prepared" | "sending" | "sent";
  what: string;
  why: string;
  /** Plain words, or a link to the job or mail it came from. */
  source: ReactNode;
  certainty: { kind: Truth; ownData?: boolean };
  ifNothing: string;
  draft?: Draft;
  /** Seconds before a "sending" item goes out. */
  seconds?: number;
  sentAt?: Date;
  /** Gets the text as the person left it (edits included). */
  onSend?: (text: string) => void;
  onUndo?: () => void;
  onSent?: () => void;
  undo?: UndoInfo;
  /** The item's own buttons (I applied, Skip, Review). */
  actions?: ReactNode;
};

function Sending({ seconds, onSent, onUndo }: Pick<Props, "seconds" | "onSent" | "onUndo">) {
  const left = useCountdown(seconds ?? 30, onSent);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p className="font-semibold">{`Sending in ${left} s`}</p>
      <SecondaryButton onClick={onUndo}>Undo</SecondaryButton>
    </div>
  );
}

/**
 * The one card for anything CareerOS prepares or does: what, why, source, how sure, if you do nothing, undo.
 * The 30 s undo window here is display only: the real send must be scheduled on the server with a cancel window.
 */
export function AutomaticItemCard(p: Props) {
  const id = useId();
  const [text, setText] = useState(p.draft?.text ?? "");
  const time = p.sentAt?.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return (
    <article
      aria-labelledby={id}
      className="grid gap-2 rounded-2xl border border-line bg-surface p-4 text-body text-ink"
    >
      <h3 id={id} className="text-h2 font-semibold">
        {p.what}
      </h3>
      <dl className="grid gap-1 text-muted">
        <div>
          <dt className="inline font-semibold">Why: </dt>
          <dd className="inline">{p.why}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">Source: </dt>
          <dd className="inline">{p.source}</dd>
        </div>
        <div>
          <dt className="inline font-semibold">How sure: </dt>
          <dd className="inline">{certaintyWord(p.certainty.kind, p.certainty.ownData)}</dd>
        </div>
        {p.status !== "sent" && (
          <div>
            <dt className="inline font-semibold">If you do nothing: </dt>
            <dd className="inline">{p.ifNothing}</dd>
          </div>
        )}
        {p.undo && (
          <div>
            <dt className="inline font-semibold">Undo: </dt>
            {"cannot" in p.undo ? (
              <dd className="inline">{`Cannot undo: ${p.undo.cannot}.`}</dd>
            ) : (
              <dd className="inline">
                {p.undo.until ? `until ${p.undo.until}` : "you can undo this"}
              </dd>
            )}
          </div>
        )}
      </dl>
      {p.undo && "onUndo" in p.undo && (
        <div>
          <SecondaryButton aria-label={p.undo.name} busy={p.undo.busy} onClick={p.undo.onUndo}>
            {p.undo.text ?? "Undo"}
          </SecondaryButton>
        </div>
      )}
      {p.draft && (
        <section className="grid gap-2 rounded-xl bg-soft p-3">
          <p className="font-semibold">Draft by CareerOS AI</p>
          <ul className="list-disc pl-5 text-muted">
            {p.draft.facts.map((f) => (
              <li key={f.fact}>{`${f.fact} (from ${f.from})`}</li>
            ))}
          </ul>
          <textarea
            aria-label="Draft text"
            value={text}
            readOnly={p.status !== "prepared"}
            onChange={(e) => setText(e.target.value)}
            rows={3}
            className="rounded-xl border border-line-strong bg-surface p-2"
          />
        </section>
      )}
      {p.status === "prepared" && (
        <div>
          <PrimaryButton onClick={() => p.onSend?.(text)}>Send</PrimaryButton>
        </div>
      )}
      {p.status === "sending" && <Sending {...p} />}
      {p.actions}
      {p.status === "sent" && (
        <p>
          <span className="font-semibold">{`Sent ${time ?? ""}`}</span>
          <span className="block text-muted">Sent. It can&apos;t be unsent.</span>
        </p>
      )}
    </article>
  );
}
