import {
  type NotificationSettings,
  getGetNotificationSettingsQueryKey,
  useGetNotificationSettings,
  useListNotifications,
  usePutNotificationSettings,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

const DEFAULT = { start: "22:00", end: "07:00" };
const field = "min-h-11 rounded-full border border-line-strong bg-surface px-3";

function QuietForm({ initial }: { initial: NotificationSettings }) {
  const queryClient = useQueryClient();
  const quietNow = useListNotifications().data?.quiet;
  const window = initial.quiet_hours;
  const [start, setStart] = useState((window ?? DEFAULT).start);
  const [end, setEnd] = useState((window ?? DEFAULT).end);
  const save = usePutNotificationSettings({
    mutation: {
      onSuccess: (saved) => queryClient.setQueryData(getGetNotificationSettingsQueryKey(), saved),
    },
  });
  // The window may cross midnight; only start = end is meaningless.
  const empty = start === end;
  const put = (quiet_hours: NotificationSettings["quiet_hours"]) =>
    save.mutate({ data: { quiet_hours } });

  return (
    <>
      <p className="font-medium">
        {window ? `Quiet from ${window.start} to ${window.end}.` : "No quiet hours."}
      </p>
      {quietNow && <p>It is quiet now: nothing shows as new.</p>}
      <div className="flex flex-wrap items-center gap-3">
        <label className="inline-flex items-center gap-2">
          Quiet from
          <input
            type="time"
            value={start}
            onChange={(event) => setStart(event.target.value)}
            className={field}
          />
        </label>
        <label className="inline-flex items-center gap-2">
          Quiet to
          <input
            type="time"
            value={end}
            onChange={(event) => setEnd(event.target.value)}
            className={field}
          />
        </label>
        <SecondaryButton
          busy={save.isPending}
          onClick={() => !empty && put({ start, end })}
          aria-disabled={empty}
        >
          {window ? "Save times" : "Turn on"}
        </SecondaryButton>
        {window && (
          <SecondaryButton busy={save.isPending} onClick={() => put(null)}>
            Turn off
          </SecondaryButton>
        )}
      </div>
      {(empty || save.isError) && (
        <p role="alert" className="text-danger">
          {empty ? "Start and end must differ." : "Could not save. Try again."}
        </p>
      )}
    </>
  );
}

/** Quiet hours (CO-AUTO-06): in the person's own time zone (set above), nothing shows as new in the
 * bell and opening it does not use the news up. In the app only. */
export function NotificationsSection() {
  const heading = useId();
  const settings = useGetNotificationSettings();
  return (
    <section aria-labelledby={heading} className="flex flex-col gap-2">
      <h3 id={heading} className="font-semibold">
        Quiet hours
      </h3>
      <p className="text-small text-muted">
        Between these times the bell shows nothing as new. What came meanwhile is still new when
        they end.
      </p>
      {settings.isError && <p role="alert">The notification settings could not be loaded.</p>}
      {settings.data && (
        <QuietForm key={JSON.stringify(settings.data.quiet_hours)} initial={settings.data} />
      )}
    </section>
  );
}
