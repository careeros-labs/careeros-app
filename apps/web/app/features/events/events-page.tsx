import {
  type HiringEventOut,
  getListEventsQueryKey,
  useAddEvent,
  useDeleteEvent,
  useListEvents,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Checkbox } from "../../components/checkbox";
import { LoadError } from "../../lib/load-error";
import { SafeLink } from "../../lib/safe-link";
import { serverReason } from "../../lib/server-reason";
import { PageHeader } from "../../shell/page-header";

const box = "rounded-2xl border border-line-strong bg-surface p-2";
const day = new Intl.DateTimeFormat("en-US", {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

function useReload() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: getListEventsQueryKey() });
}

function Event({ event }: { event: HiringEventOut }) {
  const reload = useReload();
  const [asking, setAsking] = useState(false);
  const remove = useDeleteEvent({ mutation: { onSettled: reload } });
  const where = event.online ? "Online" : event.place;
  return (
    <li className="flex flex-col gap-1 rounded-2xl border border-line p-3">
      <p dir="auto" className="font-medium">
        {event.title}
      </p>
      <p className="text-small">
        {[event.on ? day.format(new Date(event.on)) : "Day not given: check the source", where]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <p className="text-small text-muted">
        {event.job_id ? (
          <Link to={`/jobs/${event.job_id}`} className="underline">
            {event.source_text}
          </Link>
        ) : (
          <span dir="auto">{event.source_text}</span>
        )}
        {event.url && (
          <>
            {" · "}
            <SafeLink href={event.url}>Event page</SafeLink>
          </>
        )}
      </p>
      {event.id && (
        <div className="flex flex-wrap gap-2">
          {asking ? (
            <>
              <SecondaryButton
                disabled={remove.isPending}
                onClick={() => remove.mutate({ eventId: event.id! })}
              >
                Yes, remove
              </SecondaryButton>
              <SecondaryButton onClick={() => setAsking(false)}>Keep it</SecondaryButton>
            </>
          ) : (
            <SecondaryButton onClick={() => setAsking(true)}>Remove</SecondaryButton>
          )}
        </div>
      )}
      {remove.isError && (
        <p role="alert" className="text-small text-danger">
          {serverReason(remove.error, "That did not work. Try again.")}
        </p>
      )}
    </li>
  );
}

function AddEvent() {
  const reload = useReload();
  const add = useAddEvent({ mutation: { onSettled: reload } });
  const [title, setTitle] = useState("");
  const [on, setOn] = useState("");
  const [place, setPlace] = useState("");
  const [online, setOnline] = useState(false);
  const [url, setUrl] = useState("");
  const [problem, setProblem] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || !on) return setProblem("Write the event name and pick its day.");
    setProblem("");
    add.mutate(
      {
        data: {
          title: title.trim(),
          on,
          online,
          ...(place.trim() ? { place: place.trim() } : {}),
          ...(url.trim() ? { url: url.trim() } : {}),
        },
      },
      {
        onSuccess: () => {
          setTitle("");
          setOn("");
          setPlace("");
          setOnline(false);
          setUrl("");
        },
      },
    );
  }

  return (
    <form
      aria-label="Add an event"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-2xl bg-soft p-4"
    >
      <label className="flex flex-col gap-1">
        Name
        <input
          value={title}
          maxLength={200}
          onChange={(e) => setTitle(e.target.value)}
          className={box}
        />
      </label>
      <label className="flex flex-col gap-1">
        Day
        <input type="date" value={on} onChange={(e) => setOn(e.target.value)} className={box} />
      </label>
      <label className="flex flex-col gap-1">
        Place
        <input
          value={place}
          maxLength={200}
          onChange={(e) => setPlace(e.target.value)}
          className={box}
        />
      </label>
      <Checkbox label="It is online" checked={online} onChange={setOnline} />
      <label className="flex flex-col gap-1">
        Event page (https)
        <input
          value={url}
          maxLength={300}
          inputMode="url"
          onChange={(e) => setUrl(e.target.value)}
          className={box}
        />
      </label>
      <div>
        <PrimaryButton type="submit" disabled={add.isPending}>
          Add event
        </PrimaryButton>
      </div>
      <p role="alert" className="text-danger">
        {problem ||
          (add.isError ? serverReason(add.error, "The event could not be saved. Try again.") : "")}
      </p>
    </form>
  );
}

/** L2 events radar: job fairs, hiring events and meetups, with where each one came from. */
export function EventsPage() {
  const listId = useId();
  const events = useListEvents();
  let body;
  if (events.isPending) {
    body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  } else if (events.isError) {
    body = (
      <LoadError what="Your events" error={events.error} onRetry={() => void events.refetch()} />
    );
  } else if (events.data.items.length === 0) {
    body = <p>No upcoming events yet. Add one below.</p>;
  } else {
    body = (
      <ul aria-labelledby={listId} className="flex flex-col gap-2">
        {events.data.items.map((e) => (
          <Event key={e.id ?? `${e.source}-${e.mail_id ?? e.job_id}`} event={e} />
        ))}
      </ul>
    );
  }
  return (
    <>
      <PageHeader
        title="Events radar"
        purpose="Job fairs, hiring events and meetups: ones you added, and ones found in your job mail and the jobs you track. CareerOS opens no links and sends nothing."
      />
      <div className="flex max-w-3xl flex-col gap-5">
        <section aria-labelledby={listId} className="flex flex-col gap-2">
          <h2 id={listId} className="text-h2 font-semibold">
            Coming up
          </h2>
          {body}
        </section>
        <AddEvent />
      </div>
    </>
  );
}
