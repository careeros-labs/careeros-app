import {
  type NotificationsOut,
  getListNotificationsQueryKey,
  useListNotifications,
  useReadNotifications,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router";

const when = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

/**
 * CO-NTF-03: one bell for what happened to you or needs you. Opening it marks everything seen; the
 * list that opened keeps its "New" marks until it closes, so nothing jumps while you read.
 */
export function NotificationBell() {
  const queryClient = useQueryClient();
  const feed = useListNotifications();
  const read = useReadNotifications({
    mutation: {
      onSuccess: () =>
        void queryClient.invalidateQueries({ queryKey: getListNotificationsQueryKey() }),
    },
  });
  const panel = useId();
  const button = useRef<HTMLButtonElement>(null);
  // What the person saw when they opened it.
  const [shown, setShown] = useState<NotificationsOut | null>(null);
  const close = () => {
    setShown(null);
    button.current?.focus();
  };
  // Escape closes the list; listening to the whole page is an outside system, so an effect.
  useEffect(() => {
    if (!shown) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setShown(null);
      button.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [shown]);
  if (!feed.data) return null;

  const unread = feed.data.unread;
  function open() {
    if (!feed.data) return;
    setShown(feed.data);
    if (feed.data.unread > 0) read.mutate();
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        aria-expanded={Boolean(shown)}
        aria-controls={panel}
        aria-label={unread > 0 ? `Notifications, ${unread} new` : "Notifications"}
        onClick={() => (shown ? close() : open())}
        className="relative inline-flex min-h-11 min-w-11 items-center justify-center rounded-full hover:bg-soft md:min-h-9 md:min-w-9"
      >
        <Bell size={18} aria-hidden="true" />
        {unread > 0 && (
          <span
            aria-hidden="true"
            className="absolute top-1 right-1 min-w-4 rounded-full bg-primary px-1 text-caption leading-4 font-semibold text-button-primary-fg"
          >
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {shown && (
        <section
          id={panel}
          aria-label="Notifications panel"
          className="absolute inset-x-3 top-full z-20 mt-2 flex max-h-[70dvh] flex-col gap-2 overflow-y-auto rounded-2xl border border-line-strong bg-surface p-3 text-body text-ink shadow-lg md:left-auto md:w-96"
        >
          {shown.quiet && (
            <p className="p-2 text-small text-muted">
              Quiet hours: nothing shows as new until they end.
            </p>
          )}
          {shown.items.length === 0 ? (
            <p className="p-2 text-muted">Nothing new in the last 14 days.</p>
          ) : (
            <ul aria-label="Notifications" className="flex flex-col gap-1">
              {shown.items.map((item) => (
                <li key={item.id}>
                  <Link
                    to={item.href}
                    onClick={close}
                    className="flex min-h-11 flex-col rounded-xl px-3 py-2 hover:bg-soft"
                  >
                    <span className="flex items-center gap-2">
                      <bdi className="font-medium">{item.title}</bdi>
                      {item.unread && (
                        <span className="rounded-full bg-primary-soft px-2 text-caption font-semibold text-primary">
                          New
                        </span>
                      )}
                    </span>
                    <span className="text-small">{item.text}</span>
                    <span className="text-small text-muted">{when.format(new Date(item.at))}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </>
  );
}
