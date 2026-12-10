import { type ApplicationOut, useGetApplicationTimeline } from "@careeros/api-client";

import { NoAccess, isForbidden } from "../../lib/no-access";
import { ProofSection } from "../receipts/proof-section";
import { AddEventForm } from "./add-event-form";
import { eventWords, whenText } from "./timeline-words";

/** Everything that happened on one application, newest first, with a form to add to it. */
export function TimelinePanel({ application }: { application: ApplicationOut }) {
  const timeline = useGetApplicationTimeline(application.id);

  let body;
  if (timeline.isPending) body = <p className="text-muted">Loading the timeline…</p>;
  else if (isForbidden(timeline.error)) body = <NoAccess />;
  else if (timeline.isError) {
    body = (
      <p role="alert">
        The timeline could not be loaded.{" "}
        <button type="button" onClick={() => void timeline.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (timeline.data.items.length === 0) {
    body = (
      <p className="text-muted">
        Nothing here yet. Stage changes, rounds, notes and follow-ups show up here.
      </p>
    );
  } else {
    body = (
      <ul aria-label="What happened" className="flex flex-col gap-2">
        {timeline.data.items.map((event) => (
          <li key={event.id} className="flex flex-col gap-0.5 border-l-2 border-line pl-3">
            <span className="flex flex-wrap gap-x-2">
              <strong className="font-medium">{eventWords(event)}</strong>
              <time dateTime={event.at} className="text-small text-muted">
                {whenText(event.at)}
              </time>
              {event.imported && <span className="text-small text-muted">Imported</span>}
            </span>
            {event.reason && <p className="text-small text-muted">{event.reason}</p>}
            {event.note && (
              <p dir="auto" className="whitespace-pre-wrap">
                {event.note}
              </p>
            )}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section
      aria-label={`Timeline for ${application.job.title}`}
      className="flex flex-col gap-4 py-2"
    >
      <AddEventForm applicationId={application.id} />
      {body}
      <ProofSection applicationId={application.id} />
    </section>
  );
}
