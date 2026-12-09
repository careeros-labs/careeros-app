import { useGetMe, useStartEmailSignIn } from "@careeros/api-client";
import { type FormEvent, useRef, useState } from "react";
import { Navigate, useSearchParams } from "react-router";

import { AuthPage, pillButton } from "./auth-page";
import { errorCode } from "./query-client";

const badEmail = "Enter an email address like ravi@example.com.";

// Browsers read a backslash like "/" and drop tabs and newlines, so "/" + backslash + "evil.example"
// would leave the site. Control characters (below 32, and 127) are refused too.
const unsafeChar = (c: string) => c === "\\" || c.charCodeAt(0) < 32 || c.charCodeAt(0) === 127;

/** Only paths inside this app, so the next= value cannot send the user to another site. */
export function safeNext(next: string | null) {
  return next?.startsWith("/") && !next.startsWith("//") && ![...next].some(unsafeChar)
    ? next
    : "/";
}

export function SignInForm() {
  const [params] = useSearchParams();
  const me = useGetMe();
  const start = useStartEmailSignIn();
  const [fieldError, setFieldError] = useState<string>();
  const field = useRef<HTMLInputElement>(null);

  if (me.data) return <Navigate to={safeNext(params.get("next"))} replace />;

  if (start.isSuccess) {
    return (
      <AuthPage>
        <h1 ref={(heading) => heading?.focus()} tabIndex={-1} className="text-2xl font-semibold">
          Check your email
        </h1>
        <p className="mt-3 text-muted">
          We sent a link to {start.variables.data.email}. It works once, for 15 minutes.
        </p>
        <button type="button" onClick={start.reset} className="mt-6 text-primary underline">
          Use a different email
        </button>
      </AuthPage>
    );
  }

  function showFieldError(message: string) {
    setFieldError(message);
    field.current?.focus();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = field.current;
    if (!input) return;
    setFieldError(undefined);
    if (input.validity.valueMissing) return showFieldError("Enter your email address.");
    if (input.validity.typeMismatch) return showFieldError(badEmail);
    start.mutate(
      { data: { email: input.value.trim() } },
      {
        onError: (error) => {
          if (errorCode(error) === "validation_failed") showFieldError(badEmail);
        },
      },
    );
  }

  const code = errorCode(start.error);
  const formError =
    !start.isError || code === "validation_failed"
      ? undefined
      : code === "rate_limited"
        ? "Too many tries. Wait a minute, then try again."
        : "We could not reach CareerOS. Try again.";

  return (
    <AuthPage>
      <h1 className="text-2xl font-semibold">Sign in</h1>
      {params.has("signed-out") && <p className="mt-2 text-muted">You are signed out.</p>}
      <form noValidate onSubmit={submit} className="mt-6 flex flex-col gap-2">
        <label htmlFor="email" className="font-medium">
          Email
        </label>
        <input
          ref={field}
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          aria-invalid={fieldError ? true : undefined}
          aria-describedby={fieldError ? "email-error" : undefined}
          className="min-h-11 rounded-2xl border border-line-strong bg-surface px-4"
        />
        {fieldError && (
          <p id="email-error" className="text-danger">
            {fieldError}
          </p>
        )}
        <button type="submit" disabled={start.isPending} className={`${pillButton} mt-4`}>
          {start.isPending ? "Sending…" : "Email me a sign-in link"}
        </button>
        <p role="alert" className="text-danger">
          {formError}
        </p>
      </form>
    </AuthPage>
  );
}
