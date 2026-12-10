import type { MailMessageDetailOut } from "@careeros/api-client";

import { MailLink } from "./mail-link";
import { SuggestionRow } from "./suggestion-row";

/** An invite that can be added once the person links the mail: the card holds the link picker. */
export function asksForLink(mail: MailMessageDetailOut): boolean {
  return (
    !mail.interview_unclear && !mail.application && mail.suggestions.some((s) => s.kind === "round")
  );
}

/** An interview read from the opened mail: added only when the person confirms it, and only to a
 * linked application. An unclear time shows why, with nothing to confirm: CareerOS never guesses. */
export function InterviewCard({ mail }: { mail: MailMessageDetailOut }) {
  const rounds = mail.suggestions.filter((s) => s.kind === "round");
  const links = mail.suggestions.filter((s) => s.kind === "link");
  if (!mail.interview_unclear && rounds.length === 0) return null;
  let body;
  if (mail.interview_unclear) {
    body = (
      <p>
        CareerOS could not read a clear interview time, so it will not guess:{" "}
        {mail.interview_unclear} You can add the round yourself on the application.
      </p>
    );
  } else if (mail.application) {
    body = (
      <ul className="flex flex-col gap-2">
        {rounds.map((s) => (
          <SuggestionRow key={s.id} suggestion={s} yes="Confirm" />
        ))}
      </ul>
    );
  } else if (links.length > 0) {
    body = (
      <>
        <p>Pick the application this mail is about first; then you can add the interview.</p>
        <ul className="flex flex-col gap-2">
          {links.map((s) => (
            <SuggestionRow key={s.id} suggestion={s} />
          ))}
        </ul>
        <p>Or find it among all your applications:</p>
        <MailLink mail={mail} />
      </>
    );
  } else {
    body = (
      <>
        <p>Link this mail to the application it is about; then you can add the interview.</p>
        <MailLink mail={mail} />
      </>
    );
  }
  return (
    <section
      aria-labelledby="add-interview"
      className="flex flex-col gap-2 rounded-card border border-line p-3"
    >
      <h3 id="add-interview" className="font-semibold">
        Add this interview
      </h3>
      {body}
    </section>
  );
}
