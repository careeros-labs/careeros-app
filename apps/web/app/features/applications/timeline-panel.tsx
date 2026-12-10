import {
  type ApplicationOut,
  type TimelineEventOut,
  useGetApplicationTimeline,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { NoAccess, isForbidden } from "../../lib/no-access";
import { UndoMailMove } from "../inbox/moved-by-mail";
import { ProofSection } from "../receipts/proof-section";
import { AddEventForm } from "./add-event-form";
import { PostingChanges } from "./posting-changes";
import { reloadTracker } from "./stage-select";
import { VendorCopy } from "./vendor-copy";
import { StoryCheckPanel } from "./story-check";
import { eventWords, whenText } from "./timeline-words";

const UNDO_DAYS_MS = 30 * 86_400_000;

// Only moves a mail made on its own carry a reason.
const byMail = (event: TimelineEventOut) =>
  event.type === "stage_changed" && event.actor === "system" && event.reason !== null;

/**
 * The one row the server still lets the person undo: a move by mail that is the newest stage move
 * and under 30 days old. The list comes newest first.
 */
function undoableMailMove(items: TimelineEventOut[]): string | null {
  const last = items.find((event) => event.type === "stage_changed");
  return last && byMail(last) && Date.now() - Date.parse(last.at) < UNDO_DAYS_MS ? last.id : null;
}

/** Everything that happened on one application, newest first, with a form to add to it. */
export function TimelinePanel({ application }: { application: ApplicationOut }) {
  const timeline = useGetApplicationTimeline(application.id);
  const queryClient = useQueryClient();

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
    const undoable = undoableMailMove(timeline.data.items);
    body = (
      <ul aria-label="What happened" className="flex flex-col gap-2">
        {timeline.data.items.map((event) => (
          <li key={event.id} className="flex flex-col gap-0.5 border-l-2 border-line pl-3">
            <span className="flex flex-wrap items-center gap-x-2">
              <strong className="font-medium">{eventWords(event)}</strong>
              <time dateTime={event.at} className="text-small text-muted">
                {whenText(event.at)}
              </time>
              {event.imported && <span className="text-small text-muted">Imported</span>}
              {byMail(event) && (
                <UndoMailMove
                  eventId={event.id}
                  version={application.version}
                  label="Undo the move made by mail"
                  canUndo={event.id === undoable}
                  reload={() => reloadTracker(queryClient, application.id)}
                />
              )}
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
      {application.applied_at && <PostingChanges applicationId={application.id} />}
      <ProofSection applicationId={application.id} />
      <VendorCopy applicationId={application.id} />
      <StoryCheckPanel applicationId={application.id} />
    </section>
  );
}
