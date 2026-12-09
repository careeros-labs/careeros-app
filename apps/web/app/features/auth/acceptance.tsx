import { ApiError, acceptTerms, getGetMeQueryKey } from "@careeros/api-client";
import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { Link } from "react-router";

import { AuthPage, pillButton } from "./auth-page";
import { queryClient } from "./query-client";
import { useSignOutAndLeave } from "./use-sign-out-and-leave";

// The notice versions this screen shows. The final text is not written yet.
const NOTICES = { terms_version: "draft-2026-12", privacy_version: "draft-2026-12" };

/** The current versions a 422 names when the notices changed since this page was built. */
function currentNotices(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 422) return undefined;
  const details = error.details as Partial<typeof NOTICES> | undefined;
  const { terms_version, privacy_version } = details ?? {};
  return typeof terms_version === "string" && typeof privacy_version === "string"
    ? { terms_version, privacy_version }
    : undefined;
}

async function accept() {
  try {
    await acceptTerms({ is_18_or_older: true, ...NOTICES });
  } catch (error) {
    const current = currentNotices(error);
    if (!current) throw error;
    await acceptTerms({ is_18_or_older: true, ...current });
  }
  // Wait for the fresh /me, so the app shows only once the API lets the person in.
  await queryClient.invalidateQueries({ queryKey: getGetMeQueryKey() });
}

const focusHeading = (heading: HTMLHeadingElement | null) => heading?.focus();

function UnderEighteen() {
  const { signOut, pending, failed } = useSignOutAndLeave();
  return (
    <AuthPage title="CareerOS">
      <h1 ref={focusHeading} tabIndex={-1} className="text-2xl font-semibold">
        CareerOS is for people 18 or older.
      </h1>
      <button type="button" disabled={pending} onClick={signOut} className={`${pillButton} mt-6`}>
        {pending ? "Signing out…" : "Sign out"}
      </button>
      {failed && (
        <p role="alert" className="mt-2 text-danger">
          Could not sign out. Try again.
        </p>
      )}
    </AuthPage>
  );
}

type Box = "age" | "terms";
const MISSING: Record<Box, string> = {
  age: "Tick this box if you are 18 or older.",
  terms: "Tick this box to accept the Terms and the Privacy notice.",
};

/** The sign-up questions every person answers once before anything else: 18 or older, terms, privacy. */
export function AcceptanceScreen() {
  const [underage, setUnderage] = useState(false);
  const [missing, setMissing] = useState<Box[]>([]);
  const boxes = { age: useRef<HTMLInputElement>(null), terms: useRef<HTMLInputElement>(null) };
  const save = useMutation({ mutationFn: accept });

  if (underage) return <UnderEighteen />;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const empty = (["age", "terms"] as const).filter((box) => !boxes[box].current?.checked);
    setMissing(empty);
    if (empty[0]) return boxes[empty[0]].current?.focus();
    save.mutate();
  }

  function checkbox(box: Box, label: string, hint?: string) {
    const invalid = missing.includes(box);
    const describedBy = [hint, invalid && `${box}-error`].filter(Boolean).join(" ");
    return (
      <div className="flex flex-col gap-1">
        <div className="flex items-start gap-3">
          <input
            ref={boxes[box]}
            id={box}
            type="checkbox"
            aria-invalid={invalid || undefined}
            aria-describedby={describedBy || undefined}
            className="mt-1 size-5 shrink-0 accent-primary"
          />
          <label htmlFor={box} className="font-medium">
            {label}
          </label>
        </div>
        {invalid && (
          <p id={`${box}-error`} className="ml-8 text-danger">
            {MISSING[box]}
          </p>
        )}
      </div>
    );
  }

  return (
    <AuthPage title="Before you start">
      <h1 ref={focusHeading} tabIndex={-1} className="text-2xl font-semibold">
        Before you start
      </h1>
      <form noValidate onSubmit={submit} className="mt-6 flex flex-col gap-4">
        <fieldset className="flex flex-col gap-4">
          <legend className="mb-2 text-muted">Confirm both to use CareerOS</legend>
          {checkbox("age", "I am 18 or older")}
          {checkbox("terms", "I accept the Terms and the Privacy notice", "notices")}
          <p id="notices" className="ml-8 text-muted">
            Read the{" "}
            <Link to="/terms" target="_blank" className="text-primary underline">
              Terms
            </Link>{" "}
            and the{" "}
            <Link to="/privacy" target="_blank" className="text-primary underline">
              Privacy notice
            </Link>{" "}
            (each opens in a new tab).
          </p>
        </fieldset>
        <button type="submit" disabled={save.isPending} className={`${pillButton} mt-2`}>
          {save.isPending ? "Saving…" : "Continue"}
        </button>
        <button type="button" onClick={() => setUnderage(true)} className="text-primary underline">
          I am under 18
        </button>
        <p role="alert" className="text-danger">
          {save.isError && "We could not save your answers. Try again."}
        </p>
      </form>
    </AuthPage>
  );
}
