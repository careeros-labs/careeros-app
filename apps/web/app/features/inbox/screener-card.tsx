import { type MailMessageOut, putVendorScreen } from "@careeros/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SecondaryButton } from "../../components/button";
import { refreshMail } from "./suggestion-row";

const ANSWERS = [
  ["yes", "Yes"],
  ["no", "No"],
  ["later", "Later"],
] as const;

/** "Work with them?" for a vendor you have not dealt with yet. Never on mail with a sender
 * warning. No only hides their mail for 90 days; nothing is deleted or sent. */
export function ScreenerCard({ mail }: { mail: MailMessageOut }) {
  const queryClient = useQueryClient();
  const { vendor_key: vendor, ask, answer } = mail.screener;
  const save = useMutation({
    mutationFn: (said: "yes" | "no" | "later") => putVendorScreen(vendor ?? "", { answer: said }),
    onSuccess: () => refreshMail(queryClient),
  });
  if (!vendor || mail.sender_warnings.length > 0 || (!ask && !answer)) return null;
  return (
    <fieldset
      aria-label="Work with this vendor?"
      className="flex min-w-0 flex-col gap-2 rounded-card border border-line p-3"
    >
      <p className="font-medium">
        {ask ? (
          <>
            Work with <bdi>{vendor}</bdi>?
          </>
        ) : (
          <>
            You said <bdi>{answer}</bdi> for <bdi>{vendor}</bdi>.
          </>
        )}
      </p>
      <p className="text-small text-muted">
        {ask
          ? "This is their first mail. No hides their mail for 90 days; it stays in your list."
          : "You can change your answer any time."}
      </p>
      <div className="flex flex-wrap gap-2">
        {ANSWERS.map(([value, label]) => (
          <SecondaryButton
            key={value}
            aria-pressed={answer === value}
            busy={save.isPending}
            onClick={() => save.mutate(value)}
          >
            {label}
          </SecondaryButton>
        ))}
      </div>
      {save.isError && (
        <p role="alert" className="text-small text-danger">
          That did not work. Try again.
        </p>
      )}
    </fieldset>
  );
}
