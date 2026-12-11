import { pauseAutopilot, useGetAfterAccept } from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";

/** Right after Accept: two offers, both only on a click. Pause autopilot up to the start date, and
 * read a withdrawal note for each other open application. CareerOS sends nothing: the person
 * copies a note and sends it themselves. */
export function AfterAccept({ offerId }: { offerId: string }) {
  const offered = useGetAfterAccept(offerId);
  const [paused, setPaused] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState("");
  const [tomorrow] = useState(() => new Date(Date.now() + 86_400_000).toISOString().slice(0, 10));
  if (!offered.data) return null;
  const { autopilot, withdrawals } = offered.data;
  // A pause with no date, or a past one, would END a pause: always send a real future day.
  const until = autopilot.suggested_until ?? (picked || null);
  const showPause = !autopilot.paused && !paused;
  if (!showPause && !withdrawals.length && !paused) return null;

  async function pause() {
    if (!until) return;
    setFailed(false);
    try {
      // Say "paused" only when the answer says so.
      const answer = await pauseAutopilot({ until });
      if (answer.paused) setPaused(until);
      else setFailed(true);
    } catch {
      setFailed(true);
    }
  }

  return (
    <div className="flex flex-col gap-2 text-small">
      {paused && <output>Autopilot is paused until {paused}.</output>}
      {showPause && (
        <div className="flex flex-wrap items-center gap-2">
          <p>
            You have a job now. Pause autopilot{autopilot.suggested_until ? ` until ${until}` : ""}?
            It stops making new applications; you can turn it back on any time.
          </p>
          {!autopilot.suggested_until && (
            <label className="flex items-center gap-1">
              Pause until
              <input
                type="date"
                min={tomorrow}
                value={picked}
                onChange={(e) => setPicked(e.target.value)}
                className="min-h-11 rounded border border-line px-2"
              />
            </label>
          )}
          {until && <SecondaryButton onClick={() => void pause()}>Pause autopilot</SecondaryButton>}
        </div>
      )}
      {failed && <p role="alert">Autopilot is NOT paused. Check the date and try again.</p>}
      {withdrawals.length > 0 && (
        <details>
          <summary>
            Withdraw from your {withdrawals.length} other open{" "}
            {withdrawals.length === 1 ? "application" : "applications"}? Drafts to read and send
            yourself
          </summary>
          <ul className="mt-2 flex flex-col gap-3">
            {withdrawals.map((w) => (
              <li key={w.application_id}>
                <p className="font-medium">
                  <bdi>{w.job_title}</bdi>
                  {w.company && (
                    <>
                      {" · "}
                      <bdi>{w.company}</bdi>
                    </>
                  )}
                </p>
                <textarea
                  readOnly
                  aria-label={`Note for ${w.job_title}`}
                  className="w-full rounded border border-line p-2"
                  rows={6}
                  value={`${w.subject}\n\n${w.body}`}
                />
              </li>
            ))}
          </ul>
          <p className="text-muted">
            Nothing is sent from here. After you send a note, move that application to Withdrawn.
          </p>
        </details>
      )}
    </div>
  );
}
