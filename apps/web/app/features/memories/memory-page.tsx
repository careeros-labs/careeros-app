import {
  getListMemoriesQueryKey,
  useListMemories,
  usePutMemorySettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { MemoryItem } from "./memory-item";

/** Everything CareerOS learned from the person's edits (CO-AI-05), and the learning switch. */
export function MemoryPage() {
  const queryClient = useQueryClient();
  const memories = useListMemories();
  const settings = usePutMemorySettings({
    mutation: {
      onSuccess: () => queryClient.invalidateQueries({ queryKey: getListMemoriesQueryKey() }),
    },
  });

  let body;
  if (memories.isPending) body = <p className="text-muted">Loading…</p>;
  else if (memories.isError) {
    body = (
      <p role="alert">
        What CareerOS remembers could not be loaded.{" "}
        <button type="button" onClick={() => void memories.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const on = settings.variables?.data.learn_from_edits ?? memories.data.learn_from_edits;
    body = (
      <>
        <label className="inline-flex min-h-11 items-center gap-2">
          <input
            type="checkbox"
            role="switch"
            checked={on}
            aria-checked={on}
            disabled={settings.isPending}
            onChange={(event) =>
              settings.mutate({ data: { learn_from_edits: event.target.checked } })
            }
          />
          Learn from my edits
          <span aria-hidden="true" className="font-medium">
            {on ? "On" : "Off"}
          </span>
        </label>
        <p className="text-muted">
          {on
            ? "When you change a draft, CareerOS may keep a short rule from it, shown here."
            : "Nothing new is learned. What is below stays until you delete it."}
        </p>
        {settings.isError && (
          <p role="alert" className="text-danger">
            Could not save the switch. Try again.
          </p>
        )}
        {memories.data.items.length === 0 ? (
          <p>Nothing yet. Rules learned from your edits will show here.</p>
        ) : (
          <ul aria-label="What CareerOS remembers" className="flex flex-col gap-3">
            {memories.data.items.map((memory) => (
              <MemoryItem key={memory.id} memory={memory} />
            ))}
          </ul>
        )}
      </>
    );
  }

  return (
    <section className="flex max-w-prose flex-col items-start gap-3">
      {body}
      <p className="text-muted">
        Your facts (name, work status, skills) are not copied here: they live in{" "}
        <Link to="/me" className="font-medium text-primary underline">
          Me
        </Link>
        . Legal answers are only changed by you, in Profile. Assistant chats are not saved, so they
        never become memories.
      </p>
    </section>
  );
}
