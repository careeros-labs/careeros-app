import { type MailStatusOut, useGetMailStatus } from "@careeros/api-client";
import { Link } from "react-router";

import { MailSection } from "./mail-section";

// The job boards named in the requirements, in their order, then any other board whose alerts are read. `alerts`: the API's key for this board
// in mailjobs/alerts.py when it reads the board's job alert mails, else null. An API test checks
// that every board the API reads is listed here.
const BOARDS: { name: string; alerts: string | null }[] = [
  { name: "Dice", alerts: "dice" },
  { name: "Indeed", alerts: "indeed" },
  { name: "ZipRecruiter", alerts: "ziprecruiter" },
  { name: "Monster", alerts: "monster" },
  { name: "LinkedIn", alerts: "linkedin" },
  { name: "Wellfound", alerts: "wellfound" },
  { name: "Work at a Startup", alerts: null },
  { name: "Glassdoor", alerts: "glassdoor" },
  { name: "foundit", alerts: null },
  // Not in the requirements' list; listed because its alert mails are read.
  { name: "HiringCafe", alerts: "hiringcafe" },
];

// Gmail's state says only whether CareerOS reads the mailbox, never that the person gets this board's
// alerts, so every line names Gmail and the board separately.
function alertStatus(board: string, mail: MailStatusOut | undefined, isError: boolean): string {
  if (isError) return "Could not be loaded. See Mail above.";
  if (!mail) return "Loading…";
  if (!mail.connected) {
    return `Not connected. Connect Gmail above, then job alerts from ${board} in your Gmail become jobs in CareerOS.`;
  }
  if (mail.needs_reconnect) {
    return `Stopped. Google removed CareerOS's access to your Gmail, so job alerts from ${board} are not read. Connect Gmail again above.`;
  }
  if (mail.paused) {
    return `Paused. Mail reading is paused above, so job alerts from ${board} in your Gmail are not read.`;
  }
  return `Read from your Gmail. When a job alert from ${board} arrives, each job in it becomes a job in CareerOS. Set up alerts on ${board} to use this.`;
}

/** Every job board, what CareerOS reads from it today, and what is not built yet. */
export function JobBoards() {
  const mail = useGetMailStatus();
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
                {board.alerts ? (
                  alertStatus(board.name, mail.data, mail.isError)
                ) : (
                  <span className="text-muted">Not available yet.</span>
                )}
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
