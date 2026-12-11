import {
  type EeoPolicySharePolicy,
  getGetEeoPolicyQueryKey,
  useGetEeoPolicy,
  usePutEeoPolicy,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

const CHOICES: [EeoPolicySharePolicy, string, string][] = [
  ["always_decline", "Always decline", "Forms get their own “Decline to self-identify” choice."],
  ["use_my_answers", "Use my answers", "Forms get the EEO answers you saved below."],
  ["ask_me_each_time", "Ask me each time", "CareerOS leaves these questions for you."],
];

/** CO-ANS-05: what forms get for voluntary EEO questions (gender, race, veteran, disability). */
export function EeoPolicySection({ profileId }: { profileId: string }) {
  const queryClient = useQueryClient();
  const policy = useGetEeoPolicy(profileId);
  const change = usePutEeoPolicy({
    mutation: {
      onSuccess: (next) => queryClient.setQueryData(getGetEeoPolicyQueryKey(profileId), next),
    },
  });

  let body;
  if (policy.isPending) body = <p className="text-muted">Loading…</p>;
  else if (policy.isError) {
    body = (
      <p role="alert">
        This setting could not be loaded.{" "}
        <button type="button" onClick={() => void policy.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    body = (
      <>
        <fieldset aria-labelledby="eeo-heading" className="flex flex-col gap-2">
          {CHOICES.map(([value, label, what]) => (
            <label key={value} className="inline-flex min-h-11 items-center gap-2">
              <input
                type="radio"
                name="eeo-policy"
                checked={policy.data.share_policy === value}
                onChange={() => change.mutate({ profileId, data: { share_policy: value } })}
              />
              <span>
                <span className="font-medium">{label}</span> · {what}
              </span>
            </label>
          ))}
        </fieldset>
        {change.isError && (
          <p role="alert" className="text-danger">
            Could not change this. Try again.
          </p>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby="eeo-heading" className="flex flex-col items-start gap-2">
      <h3 id="eeo-heading" className="font-semibold">
        EEO questions (voluntary)
      </h3>
      <p className="text-muted">Your EEO answers are never used to match, rank or write with AI.</p>
      {body}
    </section>
  );
}
