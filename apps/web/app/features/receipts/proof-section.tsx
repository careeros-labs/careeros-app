import {
  type ReceiptOut,
  getDownloadReceiptUrl,
  getListReceiptsQueryKey,
  useAddFileReceipt,
  useAddTextReceipt,
  useDeleteReceipt,
  useListReceipts,
  useSavePostingReceipt,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { focusAfterRemove, focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { dateText } from "../money/words";

const MAX_FILE = 10_000_000;

function kindText(receipt: ReceiptOut) {
  if (receipt.kind === "posting") {
    return receipt.automatic
      ? "The posting as it was when you applied"
      : "The posting as it was when you saved it";
  }
  if (receipt.kind === "confirmation_text") return "Confirmation you pasted";
  return receipt.content_type === "application/pdf" ? "PDF you added" : "Screenshot you added";
}

function ReceiptItem({
  applicationId,
  receipt,
  headingId,
}: {
  applicationId: string;
  receipt: ReceiptOut;
  headingId: string;
}) {
  const queryClient = useQueryClient();
  const self = useRef<HTMLLIElement>(null);
  const ask = useAskFirst();
  const remove = useDeleteReceipt({
    mutation: {
      onSettled: () =>
        queryClient.invalidateQueries({ queryKey: getListReceiptsQueryKey(applicationId) }),
    },
  });
  return (
    <li ref={self} className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <span>
        {kindText(receipt)} · {dateText(receipt.happened_at)}
      </span>
      <a
        href={getDownloadReceiptUrl(applicationId, receipt.id)}
        className="font-medium text-primary underline"
      >
        Download
      </a>
      {ask.asking ? (
        <>
          <button
            type="button"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(
                { applicationId, receiptId: receipt.id },
                {
                  onSuccess: () =>
                    focusAfterRemove(self.current, document.getElementById(headingId)),
                },
              )
            }
            onKeyDown={ask.keepOnEscape}
            className="font-medium text-danger underline"
          >
            Yes, delete
          </button>
          <button
            type="button"
            ref={focusOnOpen}
            onClick={ask.keep}
            onKeyDown={ask.keepOnEscape}
            className="underline"
          >
            Keep it
          </button>
        </>
      ) : (
        <button type="button" ref={ask.askRef} onClick={ask.ask} className="underline">
          Delete
        </button>
      )}
    </li>
  );
}

/** Proof of one application: the posting as it was, a pasted confirmation, a screenshot or PDF. */
export function ProofSection({ applicationId }: { applicationId: string }) {
  const id = useId();
  const queryClient = useQueryClient();
  const reload = () =>
    queryClient.invalidateQueries({ queryKey: getListReceiptsQueryKey(applicationId) });
  const receipts = useListReceipts(applicationId);
  const [message, setMessage] = useState("");
  const [text, setText] = useState("");
  const done = (words: string) => ({
    onSuccess: () => setMessage(words),
    onError: () => setMessage("That could not be saved. Try again."),
    onSettled: reload,
  });
  const posting = useSavePostingReceipt({ mutation: done("The posting is kept.") });
  const pasted = useAddTextReceipt({ mutation: done("The confirmation is kept.") });
  const file = useAddFileReceipt({ mutation: done("The file is kept.") });

  function saveText(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return setMessage("Paste the confirmation first.");
    pasted.mutate({ applicationId, data: { text } }, { onSuccess: () => setText("") });
  }

  function choose(picked: File | undefined) {
    if (!picked) return;
    if (picked.size > MAX_FILE) return setMessage("That file is over 10 MB.");
    file.mutate({ applicationId, data: { file: picked } });
  }

  const items = receipts.data?.items ?? [];
  const mails = receipts.data?.confirmation_mails ?? [];
  const answers = receipts.data?.answers_prepared ?? [];
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-2xl bg-soft p-3">
      <h3 id={id} tabIndex={-1} className="font-semibold">
        Proof
      </h3>
      {receipts.isError ? (
        <p role="alert">The proof could not be loaded.</p>
      ) : items.length === 0 ? (
        <p className="text-muted">
          Nothing kept yet. The posting is kept when you mark this applied.
        </p>
      ) : (
        <ul aria-label="Proof kept" className="flex flex-col gap-1">
          {items.map((receipt) => (
            <ReceiptItem
              key={receipt.id}
              applicationId={applicationId}
              receipt={receipt}
              headingId={id}
            />
          ))}
        </ul>
      )}
      {mails.length > 0 && (
        <ul aria-label="Confirmation mail" className="flex flex-col gap-1">
          {mails.map((mail) => (
            <li key={mail.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>
                Confirmation mail: <bdi>{mail.subject}</bdi> · {dateText(mail.received_at)}
              </span>
              <Link
                to={`/inbox?mail=${mail.id}`}
                aria-label={`Open: ${mail.subject}`}
                className="inline-flex min-h-11 items-center font-medium text-primary underline"
              >
                Open
              </Link>
            </li>
          ))}
        </ul>
      )}
      {answers.length > 0 && (
        <div className="flex flex-col gap-1">
          <ul aria-label="Answers CareerOS prepared" className="flex flex-col gap-1">
            {answers.map((prepared) => (
              <li key={prepared.question}>
                <span className="text-muted">{prepared.question}</span>
                <br />
                <bdi>{prepared.answer}</bdi>
              </li>
            ))}
          </ul>
          <p className="text-small text-muted">
            Saved when you marked it applied. What you typed on the employer's form may differ.
          </p>
        </div>
      )}
      <div>
        <SecondaryButton busy={posting.isPending} onClick={() => posting.mutate({ applicationId })}>
          Save the posting now
        </SecondaryButton>
      </div>
      <form onSubmit={saveText} className="flex flex-col gap-2">
        <label className="flex flex-col gap-1">
          Paste the confirmation
          <textarea
            value={text}
            maxLength={20000}
            onChange={(e) => setText(e.target.value)}
            rows={3}
            className="rounded-2xl border border-line-strong bg-surface p-2"
          />
        </label>
        <div>
          <SecondaryButton type="submit" busy={pasted.isPending}>
            Save confirmation
          </SecondaryButton>
        </div>
      </form>
      <label className="flex flex-col gap-1">
        Add a screenshot or PDF
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp,application/pdf"
          onChange={(e) => choose(e.target.files?.[0])}
        />
      </label>
      <output className="text-small">{message}</output>
    </section>
  );
}
