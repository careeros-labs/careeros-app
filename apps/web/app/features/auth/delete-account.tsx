import {
  getGetAccountDeletionQueryKey,
  useCancelAccountDeletion,
  useDeleteAccount,
  useGetAccountDeletion,
  useGetDataCounts,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type RefObject, useId, useRef } from "react";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { countsText } from "../../lib/data-counts";
import { useFocusLater } from "../../lib/focus-later";
import { errorCode } from "./query-client";
import { SignInAgain } from "./sign-in-again";

const day = new Intl.DateTimeFormat(undefined, { dateStyle: "long" });

/** The confirm step: says plainly what goes, when, and that the extension is signed out now. */
function ConfirmDelete({
  dialog,
  onDeleted,
}: {
  dialog: RefObject<HTMLDialogElement | null>;
  onDeleted: () => void;
}) {
  const queryClient = useQueryClient();
  const titleId = useId();
  const remove = useDeleteAccount({
    mutation: {
      onSuccess: (deletion) => {
        onDeleted();
        queryClient.setQueryData(getGetAccountDeletionQueryKey(), deletion);
        dialog.current?.close();
      },
    },
  });
  const code = errorCode(remove.error);
  const counts = useGetDataCounts();
  const what = countsText(counts.data?.items ?? []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onClose={() => remove.reset()}
      className="mx-auto mt-[12vh] w-[min(36rem,calc(100%-2rem))] rounded-card border border-line bg-surface p-6 text-ink backdrop:bg-ink/40"
    >
      <div className="flex flex-col gap-3">
        <h2 id={titleId} className="text-h2 font-semibold">
          Delete your account?
        </h2>
        <p>
          We erase everything you keep in CareerOS: your profiles, resumes, applications, timelines,
          interview rounds, saved searches and settings.
          {what && ` That includes ${what}.`}
        </p>
        <p>
          You have 30 days to change your mind: until then, Cancel deletion on this page keeps
          everything. After that it is gone for good.
        </p>
        <p>
          The browser extension is signed out now. You stay signed in here, so you can still cancel.
          Want a copy first? Use Export all my data.
        </p>
        {code === "reauth_required" && <SignInAgain action="deleting your account" />}
        {remove.isError && code !== "reauth_required" && (
          <p role="alert" className="text-danger">
            Could not delete your account. Try again.
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <SecondaryButton autoFocus onClick={() => dialog.current?.close()}>
            Keep my account
          </SecondaryButton>
          <PrimaryButton disabled={remove.isPending} onClick={() => remove.mutate()}>
            Delete my account
          </PrimaryButton>
        </div>
      </div>
    </dialog>
  );
}

/** Delete my account, or the waiting deletion with its date and Cancel deletion. */
export function DeleteAccount() {
  const queryClient = useQueryClient();
  const deletion = useGetAccountDeletion();
  const dialog = useRef<HTMLDialogElement>(null);
  // Each step removes the button just pressed, so the focus moves to the button that takes its place.
  const next = useFocusLater();
  const cancel = useCancelAccountDeletion({
    mutation: {
      onSuccess: () => {
        next.soon();
        queryClient.setQueryData(getGetAccountDeletionQueryKey(), null);
      },
    },
  });

  let body;
  if (deletion.isPending) body = <p className="text-muted">Checking your account…</p>;
  else if (deletion.isError) {
    body = (
      <p role="alert">
        Could not check your account.{" "}
        <button type="button" onClick={() => void deletion.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (deletion.data) {
    body = (
      <div className="flex flex-col items-start gap-2 rounded-card bg-warn-bg p-4">
        <p className="font-medium">
          Your account will be deleted on {day.format(new Date(deletion.data.due_at))}. Until then
          you can change your mind.
        </p>
        <PrimaryButton ref={next.ref} disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          Cancel deletion
        </PrimaryButton>
        {cancel.isError && (
          <p role="alert" className="text-danger">
            Could not cancel. Try again.
          </p>
        )}
      </div>
    );
  } else {
    body = (
      <>
        <p className="text-muted">
          Erases everything you keep here, after 30 days to change your mind.
        </p>
        <SecondaryButton ref={next.ref} onClick={() => dialog.current?.showModal()}>
          Delete my account…
        </SecondaryButton>
        {cancel.isSuccess && <p>Deletion cancelled. Your account stays.</p>}
      </>
    );
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <h3 className="font-semibold">Delete my account</h3>
      <div aria-live="polite" className="flex flex-col items-start gap-2">
        {body}
      </div>
      <ConfirmDelete dialog={dialog} onDeleted={next.soon} />
    </div>
  );
}
