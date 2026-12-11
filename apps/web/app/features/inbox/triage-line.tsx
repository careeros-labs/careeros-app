import { type MailMessageOut, overrideMailTriage } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { refreshMail } from "./suggestion-row";

const WORDS = {
  requirement: "Looks like a real requirement",
  "recruiter note": "A recruiter note, few details",
  spam: "Looks like a mass mailing",
  "scam risk": "Scam risk: check before you answer",
  unsure: "Not sure: check the sender",
} as const;

/** A scam-risk mail the person has not reported as fine: no Track, no Reply, links as text. */
export function isFlagged(mail: MailMessageOut): boolean {
  return mail.triage?.verdict === "scam risk" && !mail.triage.overridden;
}

/** One small line with the verdict. Rules read the mail; the person decides. */
export function TriageLine({ mail }: { mail: MailMessageOut }) {
  const t = mail.triage;
  if (!t) return null;
  const warn = t.verdict === "scam risk" || t.verdict === "unsure";
  return (
    <p
      className={`w-fit rounded-full px-2 py-0.5 text-small font-medium ${warn ? "bg-warn-bg text-warn" : "bg-soft"}`}
    >
      {WORDS[t.verdict]}
      {t.overridden && " (you said it is fine)"}
    </p>
  );
}

/** Every signal with the mail's own words. The quotes are untrusted text: plain, never links. */
export function TriageWhy({ mail }: { mail: MailMessageOut }) {
  const t = mail.triage;
  if (!t || t.reasons.length === 0) return null;
  return (
    <details className="text-small">
      <summary className="inline-flex min-h-11 cursor-pointer items-center text-muted underline md:min-h-8">
        Why?
      </summary>
      <ul className="list-disc pl-5 pb-1">
        {t.reasons.map((r, i) => (
          <li key={`${r.code}-${i}`}>
            {r.text}{" "}
            <span className="break-words text-muted">
              “<bdi>{r.quote}</bdi>”
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The only button a scam-risk mail has; it is kept for this mail only, and can be taken back. */
export function TriageOverride({ mail }: { mail: MailMessageOut }) {
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (fine: boolean) => overrideMailTriage(mail.id, { fine }),
    onSuccess: () => refreshMail(queryClient),
  });
  if (mail.triage?.verdict !== "scam risk") return null;
  const fine = mail.triage.overridden;
  return (
    <div className="flex flex-col gap-1">
      <SecondaryButton onClick={() => save.mutate(!fine)} disabled={save.isPending}>
        {fine ? "Take back: flag it again" : "Report as fine"}
      </SecondaryButton>
      {save.isError && <p role="alert">That did not work. Try again.</p>}
    </div>
  );
}
