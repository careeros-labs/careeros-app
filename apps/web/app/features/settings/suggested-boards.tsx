import {
  type SourceSuggestion,
  getListSourceSuggestionsQueryKey,
  getListSourcesQueryKey,
  useAddSource,
  useDismissSourceSuggestion,
  useListSourceSuggestions,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { SafeLink } from "../../lib/safe-link";

// Admin only. Nothing is read from these boards until an admin adds one.

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function Suggestion({ suggestion }: { suggestion: SourceSuggestion }) {
  const queryClient = useQueryClient();
  const reload = () => {
    void queryClient.invalidateQueries({ queryKey: getListSourceSuggestionsQueryKey() });
    void queryClient.invalidateQueries({ queryKey: getListSourcesQueryKey() });
  };
  const add = useAddSource({ mutation: { onSuccess: reload } });
  const dismiss = useDismissSourceSuggestion({ mutation: { onSuccess: reload } });
  const { company_guess: company, url, jobs, public_jobs: shown } = suggestion;
  const busy = add.isPending || dismiss.isPending;

  return (
    <li className="flex flex-col gap-1 border-t border-line py-2">
      <p>
        <bdi className="font-medium">{company}</bdi>{" "}
        <span className="text-muted">({suggestion.reader})</span>{" "}
        <bdi className="text-small break-all">{url}</bdi>
      </p>
      <p className="text-small">
        {plural(jobs, "job links here", "jobs link here")}:{" "}
        {shown ? `${shown} public` : "only saved by people (not shown)"}
        {shown > 0 && jobs > shown && `, ${jobs - shown} saved by people`}.
        {suggestion.example_title && (
          <>
            {" "}
            For example{" "}
            <SafeLink href={suggestion.example_url}>{suggestion.example_title}</SafeLink>.
          </>
        )}
      </p>
      <div className="flex flex-wrap gap-2">
        <SecondaryButton
          aria-label={`Add ${company}`}
          disabled={busy}
          onClick={() => add.mutate({ data: { url, company, tier: "normal" } })}
        >
          Add
        </SecondaryButton>
        <SecondaryButton
          aria-label={`Dismiss ${company}`}
          disabled={busy}
          onClick={() => dismiss.mutate({ data: { url } })}
        >
          Dismiss
        </SecondaryButton>
      </div>
      {(add.isError || dismiss.isError) && (
        <p role="alert" className="text-small text-danger">
          That did not work. Try again.
        </p>
      )}
    </li>
  );
}

export function SuggestedBoards() {
  const suggestions = useListSourceSuggestions();
  let body;
  if (suggestions.isPending) body = <p className="text-muted">Loading suggestions…</p>;
  else if (suggestions.isError) {
    body = (
      <p role="alert">
        Suggestions could not be loaded.{" "}
        <button type="button" onClick={() => void suggestions.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (suggestions.data.length === 0) {
    body = (
      <p className="text-muted">
        No suggestions right now. They come from job links on board sites we do not read yet.
      </p>
    );
  } else {
    body = (
      <ul>
        {suggestions.data.map((s) => (
          <Suggestion key={s.url} suggestion={s} />
        ))}
      </ul>
    );
  }
  return (
    <section aria-labelledby="suggested-heading" className="flex flex-col gap-2">
      <h3 id="suggested-heading" className="font-semibold">
        Suggested boards
      </h3>
      <p className="text-small text-muted">
        Boards that job links point at but we do not read yet. Add starts reading one; Dismiss hides
        it for the whole team. Jobs people saved count here, but are never shown.
      </p>
      {body}
    </section>
  );
}
