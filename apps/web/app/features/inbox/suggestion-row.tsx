import {
  ApiError,
  type MailSuggestionOut,
  confirmMailSuggestion,
  dismissMailSuggestion,
} from "@careeros/api-client";
import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { STAGE_LABELS } from "../../lib/stages";
import { whenText } from "../applications/round-words";

const PROBLEMS: Record<string, string> = {
  conflict: "The application changed in another tab or device. Reload to see the latest.",
  suggestion_decided: "This was already answered. Reload to see the latest.",
  mail_not_linked: "Link this mail to an application first.",
  url_not_allowed: "The meeting link in this mail is not a normal public web address.",
};

function question(s: MailSuggestionOut): { text: string; yes: string } {
  const job = s.application ? `${s.application.job.title}` : "this job";
  const at = s.application?.job.company_name ? ` at ${s.application.job.company_name}` : "";
  if (s.kind === "stage" && s.proposed_stage === "applied") {
    return { text: `You wrote about ${job}${at}. Mark it Applied?`, yes: "Mark applied" };
  }
  if (s.kind === "stage" && s.proposed_stage) {
    return { text: `Move ${job}${at} to ${STAGE_LABELS[s.proposed_stage]}?`, yes: "Move it" };
  }
  if (s.kind === "link") return { text: `Is this mail about ${job}${at}?`, yes: "Yes, link it" };
  const round = s.interview;
  const time = round ? `${whenText(round)} your time (written in ${round.time_zone})` : "";
  return { text: `Interview on ${time}`, yes: "Add to my interviews" };
}

/** The list and the opened mail both show a mail's link and suggestions; refresh both. */
export function refreshMail(queryClient: QueryClient) {
  void queryClient.invalidateQueries({
    predicate: (q) => String(q.queryKey[0]).startsWith("/api/v1/mail/messages"),
  });
}

/** One suggestion from a mail: nothing changes until the person says yes. */
export function SuggestionRow({
  suggestion,
  yes: yesLabel,
}: {
  suggestion: MailSuggestionOut;
  yes?: string;
}) {
  const queryClient = useQueryClient();
  const done = () => refreshMail(queryClient);
  const version = suggestion.application?.version;
  const confirm = useMutation({
    mutationFn: () =>
      confirmMailSuggestion(
        suggestion.id,
        suggestion.kind === "stage" ? { headers: { "If-Match": `"${version}"` } } : undefined,
      ),
    onSuccess: done,
  });
  const dismiss = useMutation({
    mutationFn: () => dismissMailSuggestion(suggestion.id),
    onSuccess: done,
  });
  const failed = confirm.error ?? dismiss.error;
  const code = failed instanceof ApiError ? failed.code : "";
  const { text, yes: yesText } = question(suggestion);
  const yes = yesLabel ?? yesText;
  const round = suggestion.interview;
  const busy = confirm.isPending || dismiss.isPending;
  return (
    <li className="flex flex-col gap-2 rounded-card bg-soft p-3">
      <p>{text}</p>
      {round && (
        <dl className="text-small text-muted">
          {round.organizer && (
            <dd>
              From: <bdi>{round.organizer}</bdi>
            </dd>
          )}
          {round.place && (
            <dd>
              Place: <bdi>{round.place}</bdi>
            </dd>
          )}
          {/* The mail's link, shown as text: CareerOS never makes a link from mail clickable. */}
          {round.meeting_link && (
            <dd>Meeting link (copy it if you trust it): {round.meeting_link}</dd>
          )}
        </dl>
      )}
      <div className="flex flex-wrap gap-2">
        <PrimaryButton busy={busy} onClick={() => confirm.mutate()}>
          {yes}
        </PrimaryButton>
        <SecondaryButton busy={busy} onClick={() => dismiss.mutate()}>
          No
        </SecondaryButton>
      </div>
      {failed && (
        <p role="alert" className="text-small text-danger">
          {PROBLEMS[code] ?? "That did not work. Try again."}
        </p>
      )}
    </li>
  );
}
