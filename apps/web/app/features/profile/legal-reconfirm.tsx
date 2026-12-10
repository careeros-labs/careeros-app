import {
  getGetTodayQueryKey,
  useConfirmLegalCore,
  useGetMe,
  useGetToday,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";
import { type BlockStatus, blockStatus } from "../../lib/block-status";

/** Asked together with the other Today blocks (after the account loads), so one request serves
 * them all. */
function useToday() {
  const flags = useGetMe().data?.flags;
  return useGetToday({ query: { enabled: flags !== undefined } });
}

export function useLegalReconfirmStatus(): BlockStatus {
  const today = useToday();
  return blockStatus(today, today.data?.legal_reconfirm?.items.length ?? 0);
}

/** CO-ANS-09: legal answers not confirmed for 90 days (or since a new work status) are not used
 * in any form or card until the person says they are still true. */
export function LegalReconfirm() {
  const queryClient = useQueryClient();
  const today = useToday();
  const confirm = useConfirmLegalCore({
    mutation: {
      onSuccess: () => queryClient.invalidateQueries({ queryKey: getGetTodayQueryKey() }),
    },
  });
  const items = today.data?.legal_reconfirm?.items ?? [];
  if (items.length === 0) return null;
  return (
    <section
      aria-labelledby="legal-reconfirm"
      className="flex flex-col gap-3 rounded-card border border-line p-4"
    >
      <h2 id="legal-reconfirm" className="text-h2 font-semibold">
        Are these still true?
      </h2>
      <p className="text-small text-muted">
        It has been 90 days, or your work status changed. Until you confirm, CareerOS does not use
        these in job forms, on your card or when it checks which jobs fit you.
      </p>
      <ul className="list-disc pl-5">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      {confirm.isError && (
        <p role="alert" className="text-small text-danger">
          Could not save. Try again.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <PrimaryButton disabled={confirm.isPending} onClick={() => confirm.mutate()}>
          Still true
        </PrimaryButton>
        <Link to="/me" className="font-medium text-primary underline">
          Change them in your profile
        </Link>
      </div>
    </section>
  );
}
