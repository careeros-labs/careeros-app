import {
  type MemoryOut,
  getListMemoriesQueryKey,
  useDeleteMemory,
  useUpdateMemory,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";

// Edit and Delete replace the button that was pressed, so focus moves into what replaced it.
const focusOnMount = (element: HTMLElement | null) => element?.focus();
const box = "rounded-2xl border border-line-strong bg-page px-4 py-2";

/** One remembered rule: its words and where it came from, with Edit and a two-step Delete. */
export function MemoryItem({ memory }: { memory: MemoryOut }) {
  const queryClient = useQueryClient();
  const reload = () => queryClient.invalidateQueries({ queryKey: getListMemoriesQueryKey() });
  const [mode, setMode] = useState<"read" | "edit" | "delete">("read");
  const [draft, setDraft] = useState(memory.text);
  const update = useUpdateMemory({
    mutation: {
      onSuccess: () => {
        setMode("read");
        return reload();
      },
    },
  });
  const remove = useDeleteMemory({ mutation: { onSuccess: reload } });

  return (
    <li className="flex flex-col gap-2 rounded-card border border-line bg-surface p-4">
      {mode === "edit" ? (
        <>
          <textarea
            aria-label="Edit what CareerOS remembers"
            ref={focusOnMount}
            value={draft}
            maxLength={500}
            rows={2}
            onChange={(event) => setDraft(event.target.value)}
            className={box}
          />
          <span className="flex flex-wrap gap-2">
            <PrimaryButton
              disabled={update.isPending}
              onClick={() => update.mutate({ memoryId: memory.id, data: { text: draft } })}
            >
              Save
            </PrimaryButton>
            <SecondaryButton
              onClick={() => {
                setDraft(memory.text);
                setMode("read");
              }}
            >
              Cancel
            </SecondaryButton>
          </span>
          {update.isError && (
            <p role="alert" className="text-danger">
              Could not save. Try again.
            </p>
          )}
        </>
      ) : (
        <p>{memory.text}</p>
      )}
      <p className="text-small text-muted">From: {memory.source}</p>
      {mode === "read" && (
        <span className="flex flex-wrap gap-2">
          <SecondaryButton aria-label={`Edit: ${memory.text}`} onClick={() => setMode("edit")}>
            Edit
          </SecondaryButton>
          <SecondaryButton aria-label={`Delete: ${memory.text}`} onClick={() => setMode("delete")}>
            Delete
          </SecondaryButton>
        </span>
      )}
      {mode === "delete" && (
        <div className="flex flex-wrap items-center gap-2">
          <span>Forget this for good?</span>
          <PrimaryButton
            disabled={remove.isPending}
            onClick={() => remove.mutate({ memoryId: memory.id })}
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
