import type { MailMessageDetailOut } from "@careeros/api-client";

import { SuggestionRow } from "./suggestion-row";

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
      </>
    );
  } else {
    body = (
      <p>
        This mail is not linked to any of your applications, so the interview cannot be added from
        here. Add the round yourself on the application it is about.
      </p>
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
