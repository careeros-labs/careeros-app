import {
  getGetFillSharingQueryKey,
  useGetFillSharing,
  useSetFillSharing,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { Checkbox } from "../../components/checkbox";

/** CO-APP-14: whether this person's confirmed form questions (keys, never answers) count for others. */
export function FillSharingSection() {
  const queryClient = useQueryClient();
  const sharing = useGetFillSharing();
  const change = useSetFillSharing({
    mutation: {
      onSuccess: (next) => queryClient.setQueryData(getGetFillSharingQueryKey(), next),
    },
  });

  let body;
  if (sharing.isPending) body = <p className="text-muted">Loading…</p>;
  else if (sharing.isError) {
    body = (
      <p role="alert">
        This setting could not be loaded.{" "}
        <button type="button" onClick={() => void sharing.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    body = (
      <>
        <Checkbox
          label="Help others fill forms"
          checked={sharing.data.share}
          onChange={(value) => change.mutate({ data: { share: value } })}
        />
        {/* The server's own words, shown as they are, next to the switch. */}
        <p className="text-muted">{sharing.data.disclosure}</p>
        {change.isError && (
          <p role="alert" className="text-danger">
            Could not change this. Try again.
          </p>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby="fill-sharing-heading" className="flex flex-col items-start gap-2">
      <h2 id="fill-sharing-heading" className="text-h2 font-semibold">
        Form questions
      </h2>
      {body}
    </section>
  );
}
