import {
  type JournalEntryOut,
  getListJournalEntriesQueryKey,
  useDeleteJournalEntry,
  useUpdateJournalEntry,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";

const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
// Edit and Delete replace the button that was pressed, so focus moves into what replaced it.
const focusOnMount = (element: HTMLElement | null) => element?.focus();
const box = "rounded-2xl border border-line-strong bg-page px-4 py-2";

/** One entry: its date and words, with Edit and a two-step Delete. */
export function JournalEntry({ entry }: { entry: JournalEntryOut }) {
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries({ queryKey: getListJournalEntriesQueryKey() });
  const [mode, setMode] = useState<"read" | "edit" | "delete">("read");
  const [draft, setDraft] = useState(entry.text);
  const update = useUpdateJournalEntry({
    mutation: {
      onSuccess: () => {
        setMode("read");
        return reload();
      },
    },
  });
  const remove = useDeleteJournalEntry({ mutation: { onSuccess: reload } });
  const day = DAY.format(new Date(entry.created_at));

  return (
    <li className="flex flex-col gap-2 rounded-card border border-line bg-surface p-4">
      <time dateTime={entry.created_at} className="text-small text-muted">
        {day}
      </time>
      {mode === "edit" ? (
        <>
          <textarea
            aria-label="Edit the entry"
            ref={focusOnMount}
            value={draft}
            maxLength={4000}
            rows={4}
            onChange={(event) => setDraft(event.target.value)}
            className={box}
          />
          <span className="flex flex-wrap gap-2">
            <PrimaryButton
              disabled={update.isPending}
              onClick={() => update.mutate({ entryId: entry.id, data: { text: draft } })}
            >
              Save
            </PrimaryButton>
            <SecondaryButton onClick={() => setMode("read")}>Cancel</SecondaryButton>
          </span>
          {update.isError && (
            <p role="alert" className="text-danger">
              Could not save. Try again.
            </p>
          )}
        </>
      ) : (
        <p className="whitespace-pre-line">{entry.text}</p>
      )}
      {mode === "read" && (
        <span className="flex flex-wrap gap-2">
          <SecondaryButton
            aria-label={`Edit the entry from ${day}`}
            onClick={() => setMode("edit")}
          >
            Edit
          </SecondaryButton>
          <SecondaryButton
            aria-label={`Delete the entry from ${day}`}
            onClick={() => setMode("delete")}
          >
            Delete
          </SecondaryButton>
        </span>
      )}
      {mode === "delete" && (
        <div className="flex flex-wrap items-center gap-2">
          <span>Delete this entry for good?</span>
          <PrimaryButton
            disabled={remove.isPending}
            onClick={() => remove.mutate({ entryId: entry.id })}
          >
            Yes, delete
          </PrimaryButton>
          <SecondaryButton ref={focusOnMount} onClick={() => setMode("read")}>
            Keep it
          </SecondaryButton>
          {remove.isError && (
            <span role="alert" className="text-danger">
              Could not delete. Try again.
            </span>
          )}
        </div>
      )}
    </li>
  );
}
