import {
  useCreateSupportTicket,
  useGetMe,
  useReportAccessibilityBarrier,
} from "@careeros/api-client";
import { type FormEvent, useState } from "react";

import { AuthPage, pillButton } from "../features/auth/auth-page";
import { errorCode } from "../features/auth/query-client";

const field = "mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2";

// Public (NFR-10b): someone who cannot use the app must still be able to say so, so this page
// and its form work without signing in. Signed in, the report is a support ticket.
export default function Accessibility() {
  const me = useGetMe();
  const ticket = useCreateSupportTicket();
  const report = useReportAccessibilityBarrier();
  const [problem, setProblem] = useState<string>();
  const sent = ticket.isSuccess || report.isSuccess;
  const failed = ticket.error ?? report.error;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = String(form.get("text") ?? "").trim();
    const page = String(form.get("page") ?? "").trim() || null;
    if (!text) return setProblem("Write what did not work.");
    if (page && !/^\/[^/]/.test(page))
      return setProblem("Write the page like /jobs, or leave it empty.");
    setProblem(undefined);
    if (me.data) {
      ticket.mutate({ data: { question: text, page, kind: "accessibility_barrier" } });
    } else {
      const email = String(form.get("email") ?? "").trim() || null;
      report.mutate({ data: { text, page, contact_email: email } });
    }
  }

  return (
    <AuthPage title="Accessibility">
      <h1 className="text-2xl font-semibold">Accessibility</h1>
      <p className="mt-3">
        Our target is WCAG 2.2 level AA: you should be able to use every page with a keyboard alone,
        with a screen reader, and at 200% zoom.
      </p>
      <h2 className="mt-5 font-semibold">What we know is not done yet</h2>
      <ul className="mt-1 list-disc pl-5 text-small text-muted">
        <li>
          Automatic checks run on every page in our tests. They find only about half of all
          problems.
        </li>
        <li>A full check by hand, with a keyboard and VoiceOver, has not been done yet.</li>
      </ul>
      <h2 className="mt-5 font-semibold">Tell us about a barrier</h2>
      {sent ? (
        <output className="mt-2 block">
          Thank you. The team reads every report.
          {me.data ? " The answer shows on your support ticket." : ""}
        </output>
      ) : (
        <form noValidate onSubmit={submit} className="mt-2 space-y-3">
          <label className="block">
            What did not work?
            <textarea name="text" rows={4} maxLength={5000} required className={field} />
          </label>
          <label className="block">
            Which page? (optional)
            <input name="page" placeholder="/jobs" maxLength={300} className={field} />
          </label>
          {!me.data && (
            <label className="block">
              Your email, if you want an answer (optional)
              <input name="email" type="email" autoComplete="email" className={field} />
            </label>
          )}
          {(problem ?? failed) && (
            <p role="alert" className="text-small text-danger">
              {problem ??
                (errorCode(failed) === "rate_limited"
                  ? "Too many reports from here. Wait an hour, then try again."
                  : me.data
                    ? "The report was not sent. Try again."
                    : "The report was not sent. Check the email address and try again.")}
            </p>
          )}
          <button
            type="submit"
            disabled={ticket.isPending || report.isPending}
            className={pillButton}
          >
            Send report
          </button>
        </form>
      )}
    </AuthPage>
  );
}
