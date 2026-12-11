import {
  type DigestSettingsOut,
  getGetDigestSettingsQueryKey,
  useGetDigestSettings,
  usePutDigestSettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

// This browser's own time zone: the digest is made at the person's local time.
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

function DigestForm({ initial }: { initial: DigestSettingsOut }) {
  const queryClient = useQueryClient();
  const [time, setTime] = useState(initial.time);
  const save = usePutDigestSettings({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetDigestSettingsQueryKey(), saved),
    },
  });
  const zone = initial.time_zone ?? browserZone();
  const put = (on: boolean) => save.mutate({ data: { on, time, time_zone: zone } });

  return (
    <>
      <p className="font-medium">{initial.on ? `On at ${initial.time} (${zone}).` : "Off."}</p>
      <div className="flex flex-wrap items-center gap-3">
        <label className="inline-flex items-center gap-2">
          Digest time
          <input
            type="time"
            value={time}
            onChange={(event) => setTime(event.target.value)}
            className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
          />
        </label>
        {initial.on ? (
          <>
            <SecondaryButton busy={save.isPending} onClick={() => put(true)}>
              Save time
            </SecondaryButton>
            <SecondaryButton busy={save.isPending} onClick={() => put(false)}>
              Turn off
            </SecondaryButton>
          </>
        ) : (
          <SecondaryButton busy={save.isPending} onClick={() => put(true)}>
            Turn on
          </SecondaryButton>
        )}
      </div>
      {save.isError && (
        <p role="alert" className="text-danger">
          Could not save. Try again.
        </p>
      )}
    </>
  );
}

/** The daily digest (book autopilot.md:206): one summary a day of what waits for a decision, at
 * the person's own time. Off until turned on; in the app only, never mailed or pushed. */
export function DigestSection() {
  const heading = useId();
  const settings = useGetDigestSettings();
  return (
    <section aria-labelledby={heading} className="flex flex-col gap-2">
      <h3 id={heading} className="font-semibold">
        Daily digest
      </h3>
      <p className="text-small text-muted">
        Once a day, a short list of what waits for your decision. Shown on Today only; never emailed
        or pushed.
      </p>
      {settings.isError && <p role="alert">The digest settings could not be loaded.</p>}
      {settings.data && (
        <DigestForm key={`${settings.data.on}-${settings.data.time}`} initial={settings.data} />
      )}
    </section>
  );
}
