import { getGetMeQueryKey, useGetMe, useUpdateMe } from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

// For a browser that cannot list its zones; the server checks every name anyway.
const FALLBACK = [
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Phoenix",
  "America/Los_Angeles",
  "America/Anchorage",
  "Pacific/Honolulu",
  "America/Toronto",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Kolkata",
  "Asia/Singapore",
  "Australia/Sydney",
  "UTC",
];

function knownZones(): string[] {
  return typeof Intl.supportedValuesOf === "function"
    ? Intl.supportedValuesOf("timeZone")
    : FALLBACK;
}

function ZoneForm({ saved }: { saved: string | null }) {
  const queryClient = useQueryClient();
  const [choice, setChoice] = useState(saved ?? "");
  const id = useId();
  const browserZone = new Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = knownZones();
  // A saved name the browser does not list (an older alias such as Asia/Calcutta) stays choosable.
  const options = saved && !zones.includes(saved) ? [saved, ...zones] : zones;
  const save = useUpdateMe({
    mutation: { onSuccess: (me) => queryClient.setQueryData(getGetMeQueryKey(), me) },
  });

  function send(zone: string) {
    setChoice(zone);
    save.mutate({ data: { timezone: zone || null } });
  }

  return (
    <>
      {!saved && (
        <p>
          Pick your time zone so “today” starts at your own midnight. Until then, days count in UTC.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor={id}>Time zone</label>
        <select
          id={id}
          value={choice}
          onChange={(event) => setChoice(event.target.value)}
          className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
        >
          <option value="">Not set</option>
          {options.map((zone) => (
            <option key={zone} value={zone}>
              {zone}
            </option>
          ))}
        </select>
        <SecondaryButton disabled={save.isPending} onClick={() => send(choice)}>
          Save
        </SecondaryButton>
      </div>
      <SecondaryButton disabled={save.isPending} onClick={() => send(browserZone)}>
        Use my browser's time zone ({browserZone})
      </SecondaryButton>
      <output>
        {save.isSuccess && "Saved."}
        {save.isError && "Could not save. Try again."}
      </output>
    </>
  );
}

/** The person's own time zone, so reminders and "today" follow their clock. */
export function TimeZoneSection() {
  const me = useGetMe();
  return (
    <section aria-labelledby="time-zone-heading" className="flex flex-col items-start gap-2">
      <h2 id="time-zone-heading" className="text-h2 font-semibold">
        Time zone
      </h2>
      {me.isPending ? (
        <p className="text-muted">Loading…</p>
      ) : me.isError ? (
        <p role="alert">
          Your time zone could not be loaded.{" "}
          <button type="button" onClick={() => void me.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : (
        <ZoneForm saved={me.data.timezone} />
      )}
    </section>
  );
}
