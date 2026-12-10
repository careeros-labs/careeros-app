import {
  getGetAccountExportQueryKey,
  getGetMeQueryKey,
  getGetTaskQueryKey,
  getStreamLiveEventsUrl,
} from "@careeros/api-client";
import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useSyncExternalStore } from "react";

/** While the live stream is open, a screen waiting on work checks this rarely; events refresh it. */
export const LIVE_CHECK_MS = 30_000;

type LiveMessage = { type: string; data: Record<string, unknown> };

let open = false;
const listeners = new Set<() => void>();

function setOpen(next: boolean) {
  if (open === next) return;
  open = next;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** True while the live stream is open; when it is not, screens poll as before. */
export function useLiveOpen() {
  return useSyncExternalStore(
    subscribe,
    () => open,
    () => false,
  );
}

function read(text: unknown): LiveMessage | null {
  try {
    const value: unknown = JSON.parse(String(text));
    if (typeof value !== "object" || value === null || !("type" in value) || !("data" in value))
      return null;
    // The shape our own API sends (GET /api/v1/live); its data holds ids only.
    return value as LiveMessage;
  } catch {
    return null;
  }
}

// Which cached answers each event makes stale. Events carry ids only: screens refetch the rest.
function refresh(client: QueryClient, { type, data }: LiveMessage) {
  if (type === "task.done") {
    const id = String(data.task_id);
    void client.invalidateQueries({ queryKey: getGetTaskQueryKey(id) });
    void client.invalidateQueries({ queryKey: getGetAccountExportQueryKey(id) });
  } else if (type === "stream.reset") {
    void client.invalidateQueries();
  }
  // The bell (notify.service, GET /notifications) will send ids, kinds and counts only; on those,
  // refetch GET /notifications here, so the stream never becomes a second place items come from.
}

/** The signed-in person's one live stream. Mount once, inside the signed-in layout. */
export function LiveUpdates() {
  const client = useQueryClient();
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    let source: EventSource | undefined;
    let lastId: string | undefined;
    let failures = 0;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      const since = lastId === undefined ? undefined : { last_event_id: Number(lastId) };
      const stream = new EventSource(getStreamLiveEventsUrl(since));
      source = stream;
      stream.onopen = () => {
        failures = 0;
        setOpen(true);
      };
      stream.onmessage = (event: MessageEvent) => {
        if (event.lastEventId) lastId = event.lastEventId;
        const message = read(event.data);
        if (message) refresh(client, message);
      };
      stream.onerror = () => {
        setOpen(false);
        // The browser reconnects by itself, except after an error answer (401, 429, 502). Then ask
        // /me again (a 401 sends the person to sign in) and open a new stream later.
        if (stream.readyState !== EventSource.CLOSED) return;
        void client.invalidateQueries({ queryKey: getGetMeQueryKey() });
        failures += 1;
        const wait = Math.min(5_000 * 2 ** failures, 60_000);
        retry = setTimeout(connect, wait / 2 + (Math.random() * wait) / 2);
      };
    };
    connect();
    return () => {
      clearTimeout(retry);
      source?.close();
      setOpen(false);
    };
  }, [client]);
  return null;
}
