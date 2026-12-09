import {
  ApiError,
  type ApplicationOut,
  type RoundOut,
  getListInterviewRoundsQueryKey,
  getListInterviewsQueryKey,
  useCreateInterviewRound,
  useDeleteInterviewRound,
  useListInterviewRounds,
  useUpdateInterviewRound,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { blankFields, fieldsOf } from "./round-form";
import { RoundForm } from "./round-form-fields";
import { RoundSummary } from "./round-summary";
import { ROUND_TYPE_LABELS, myZone, whenText } from "./round-words";
import { CHANGED_ELSEWHERE } from "./stage-select";

/** After any change: this application's rounds and the Interviews lists load again. */
function useReloadRounds(applicationId: string) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: getListInterviewRoundsQueryKey(applicationId) }),
      queryClient.invalidateQueries({ queryKey: getListInterviewsQueryKey() }),
    ]);
}

function failureText(error: unknown, otherwise = "Could not save the round. Try again.") {
  if (!error) return null;
  return error instanceof ApiError && error.code === "conflict" ? CHANGED_ELSEWHERE : otherwise;
}

function AddRound({ applicationId, onDone }: { applicationId: string; onDone: () => void }) {
  const reload = useReloadRounds(applicationId);
  // A second Save of the same round gets the first one back (200), never a copy.
  const add = useCreateInterviewRound({ mutation: { onSuccess: onDone, onSettled: reload } });
  return (
    <RoundForm
      name="New round"
      initial={blankFields(myZone())}
      saving={add.isPending}
      failure={failureText(add.error)}
      onSave={(data) => add.mutateAsync({ applicationId, data })}
      onCancel={onDone}
    />
  );
}

function EditRound({ round, onDone }: { round: RoundOut; onDone: () => void }) {
  const reload = useReloadRounds(round.application_id);
  const edit = useUpdateInterviewRound({
    // The server only changes the version we loaded; an older one gets 409.
    request: { headers: { "If-Match": `"${round.version}"` } },
    mutation: { onSuccess: onDone, onSettled: reload },
  });
  return (
    <RoundForm
      name="Edit round"
      initial={fieldsOf(round)}
      saving={edit.isPending}
      failure={failureText(edit.error)}
      onSave={(data) => edit.mutateAsync({ roundId: round.id, data })}
      onCancel={onDone}
    />
  );
}

function RoundActions({ round, onEdit }: { round: RoundOut; onEdit: () => void }) {
  const reload = useReloadRounds(round.application_id);
  const remove = useDeleteInterviewRound({
    request: { headers: { "If-Match": `"${round.version}"` } },
    mutation: { onSettled: reload },
  });
  const what = `${ROUND_TYPE_LABELS[round.round_type]} on ${whenText(round)}`;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <SecondaryButton aria-label={`Edit ${what}`} onClick={onEdit}>
        Edit
      </SecondaryButton>
      <SecondaryButton
        aria-label={`Delete ${what}`}
        disabled={remove.isPending}
        onClick={() => {
          if (window.confirm(`Delete the ${what} round?`)) remove.mutate({ roundId: round.id });
        }}
      >
        Delete
      </SecondaryButton>
      {remove.isError && (
        <p role="alert" className="text-small text-danger">
          {failureText(remove.error, "Could not delete the round. Try again.")}
        </p>
      )}
    </div>
  );
}

/** The rounds of one application, with Add, Edit and Delete. */
export function RoundsPanel({ application }: { application: ApplicationOut }) {
  const rounds = useListInterviewRounds(application.id);
  const [editing, setEditing] = useState<string | null>(null);
  const done = () => setEditing(null);

  let body;
  if (rounds.isPending) body = <p className="text-muted">Loading rounds…</p>;
  else if (isForbidden(rounds.error)) body = <NoAccess />;
  else if (rounds.isError) {
    body = (
      <p role="alert">
        Rounds could not be loaded.{" "}
        <button type="button" onClick={() => void rounds.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (rounds.data.items.length === 0) body = <p className="text-muted">No rounds yet.</p>;
  else {
    body = (
      <ul className="flex flex-col gap-3">
        {rounds.data.items.map((round) => (
          <li key={round.id} className="flex flex-col gap-2 rounded-2xl border border-line p-3">
            {editing === round.id ? (
              <EditRound round={round} onDone={done} />
            ) : (
              <>
                <RoundSummary round={round} job={application.job} />
                <RoundActions round={round} onEdit={() => setEditing(round.id)} />
              </>
            )}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section
      aria-label={`Rounds for ${application.job.title}`}
      className="flex flex-col gap-3 py-2"
    >
      {body}
      {editing === "new" ? (
        <AddRound applicationId={application.id} onDone={done} />
      ) : (
        <div>
          <SecondaryButton onClick={() => setEditing("new")}>Add a round</SecondaryButton>
        </div>
      )}
    </section>
  );
}
