import {
  getListJournalEntriesQueryKey,
  useCreateJournalEntry,
  useListJournalEntries,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { PageHeader } from "../../shell/page-header";
import { JournalEntry } from "./journal-entry";

// Ported from careeros careeros/web/pages/career_tools.py (private journal and its crisis note).
// Always shown, never triggered by the words written: the journal reads nothing and scores nothing.
function CrisisLine() {
  return (
    <footer className="rounded-card bg-soft px-4 py-3 text-small">
      You do not have to carry this alone. In the US, call or text{" "}
      <a href="tel:988" className="font-medium underline">
        988
      </a>{" "}
      (Suicide &amp; Crisis Lifeline), any time, free. If you are in danger now, call{" "}
      <a href="tel:911" className="font-medium underline">
        911
      </a>
      .
    </footer>
  );
}

function Entries() {
  // shortcut: shows the newest 100 entries; add "Show more" when someone writes that many.
  const entries = useListJournalEntries({ limit: 100 });
  if (entries.isPending) {
    return (
      <div
        aria-hidden="true"
        className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  }
  if (entries.isError) {
    return (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p>Your journal could not be loaded.</p>
        <SecondaryButton onClick={() => void entries.refetch()}>Try again</SecondaryButton>
      </div>
    );
  }
  if (entries.data.items.length === 0) return <p>No entries yet. Write the first one above.</p>;
  return (
    <ul aria-label="Entries" className="flex flex-col gap-3">
      {entries.data.items.map((entry) => (
        <JournalEntry key={entry.id} entry={entry} />
      ))}
    </ul>
  );
}

export function JournalPage() {
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const [empty, setEmpty] = useState(false);
  const create = useCreateJournalEntry({
    mutation: {
      onSuccess: () => {
        setText("");
        return queryClient.invalidateQueries({ queryKey: getListJournalEntriesQueryKey() });
      },
    },
  });

  function save(event: FormEvent) {
    event.preventDefault();
    setEmpty(!text.trim());
    if (text.trim()) create.mutate({ data: { text } });
  }

  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <PageHeader
        title="Private journal"
        purpose="A place to write how the search feels. Only you can read it: it is stored encrypted, never read by AI and never counted."
      />
      <form onSubmit={save} noValidate className="flex flex-col gap-2">
        <label htmlFor="journal-text" className="font-medium">
          Today's entry
        </label>
        <textarea
          id="journal-text"
          value={text}
          rows={4}
          maxLength={4000}
          aria-describedby="journal-hint"
          onChange={(event) => setText(event.target.value)}
          className="rounded-2xl border border-line-strong bg-page px-4 py-2"
        />
        <p id="journal-hint" className="text-small text-muted">
          How does the search feel? What did you learn? Up to 4000 characters.
        </p>
        {empty && (
          <p role="alert" className="text-danger">
            Write something first.
          </p>
        )}
        {create.isError && (
          <p role="alert" className="text-danger">
            Could not save. Try again.
          </p>
        )}
        <span>
          <PrimaryButton type="submit" disabled={create.isPending}>
            {create.isPending ? "Saving…" : "Save entry"}
          </PrimaryButton>
        </span>
      </form>
      <CrisisLine />
      <section aria-labelledby="journal-entries" className="flex flex-col gap-3">
        <h2 id="journal-entries" className="text-h2 font-semibold">
          Your entries
        </h2>
        <Entries />
      </section>
    </div>
  );
}
