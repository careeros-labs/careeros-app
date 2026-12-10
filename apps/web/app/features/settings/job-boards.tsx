import { type MailStatusOut, useGetMailStatus } from "@careeros/api-client";
import { Link } from "react-router";

import { MailSection } from "./mail-section";

// The job boards named in the requirements, in their order. `alerts`: the API reads this board's
// job alert mails from a connected Gmail (the boards listed in mailjobs/alerts.py).
const BOARDS: { name: string; alerts: boolean }[] = [
  { name: "Dice", alerts: true },
  { name: "Indeed", alerts: true },
  { name: "ZipRecruiter", alerts: true },
  { name: "Monster", alerts: false },
  { name: "LinkedIn", alerts: true },
  { name: "Wellfound", alerts: true },
  { name: "Work at a Startup", alerts: false },
  { name: "Glassdoor", alerts: true },
  { name: "foundit", alerts: false },
];

function alertStatus(mail: MailStatusOut | undefined, isError: boolean): string {
  if (isError) return "Could not be loaded. See Mail above.";
  if (!mail) return "Loading…";
  if (!mail.connected) return "Not connected. Connect Gmail above to turn them into jobs.";
  if (mail.needs_reconnect) return "Stopped. Google removed the access: connect Gmail again above.";
  if (mail.paused) return "Paused, because mail reading is paused above.";
  return "Connected through Gmail. Each listed job becomes a job in CareerOS.";
}

/** Every job board, what CareerOS reads from it today, and what is not built yet. */
export function JobBoards() {
  const mail = useGetMailStatus();
  const alerts = alertStatus(mail.data, mail.isError);
  return (
    <div className="flex max-w-2xl flex-col gap-8">
      <MailSection />
      <section aria-labelledby="boards-heading" className="flex flex-col gap-3">
        <h2 id="boards-heading" className="text-h2 font-semibold">
          Boards
        </h2>
        <p className="text-muted">
          Today CareerOS reads the job alert mails these boards send to your Gmail. It never signs
          in to a board for you and never stores a board password.
        </p>
        <ul aria-label="Job boards" className="flex flex-col gap-3">
          {BOARDS.map((board) => (
            <li key={board.name} className="flex flex-col gap-1 rounded-lg border border-line p-3">
              <h3 className="font-semibold">{board.name}</h3>
              <p>
                Job alert mails:{" "}
                {board.alerts ? alerts : <span className="text-muted">Not available yet.</span>}
              </p>
              <p>
                Your account: <span className="text-muted">Not available yet.</span>
              </p>
              {board.name === "LinkedIn" && (
                <p>
                  <Link
                    to="/network/contacts"
                    className="inline-flex min-h-11 items-center text-primary underline"
                  >
                    Import your LinkedIn connections file
                  </Link>
                </p>
              )}
            </li>
          ))}
        </ul>
        <p className="text-small text-muted">
          Later, the browser extension links your own board account with your own sign-in: it sends
          the board's matching jobs to CareerOS and fills its quick-apply forms, and you click
          Submit. More boards are coming.
        </p>
      </section>
    </div>
  );
}
