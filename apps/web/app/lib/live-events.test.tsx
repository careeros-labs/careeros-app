import {
  getGetAccountExportQueryKey,
  getGetMeQueryKey,
  getGetTaskQueryKey,
} from "@careeros/api-client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LiveUpdates, useLiveOpen } from "./live-events";

// The browser's EventSource, played by hand: open it, send a message, or fail it.
class FakeEventSource {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  static made: FakeEventSource[] = [];
  readyState = FakeEventSource.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    FakeEventSource.made.push(this);
  }
  close() {
    this.readyState = FakeEventSource.CLOSED;
  }
  open() {
    this.readyState = FakeEventSource.OPEN;
    this.onopen?.();
  }
  send(id: string, message: unknown) {
    this.onmessage?.(
      new MessageEvent("message", { data: JSON.stringify(message), lastEventId: id }),
    );
  }
  fail(state: number) {
    this.readyState = state;
    this.onerror?.();
  }
}

const latest = () => FakeEventSource.made.at(-1) as FakeEventSource;
const stale = (client: QueryClient, key: readonly unknown[]) =>
  client.getQueryState(key)?.isInvalidated;

function Probe() {
  return <p>{useLiveOpen() ? "Live" : "Polling"}</p>;
}

function start() {
  const client = new QueryClient();
  for (const key of [
    getGetTaskQueryKey("t1"),
    getGetAccountExportQueryKey("t1"),
    getGetTaskQueryKey("t2"),
    getGetMeQueryKey(),
  ])
    client.setQueryData(key, {});
  render(
    <QueryClientProvider client={client}>
      <LiveUpdates />
      <Probe />
    </QueryClientProvider>,
  );
  return client;
}

beforeEach(() => {
  FakeEventSource.made = [];
  vi.stubGlobal("EventSource", FakeEventSource);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("LiveUpdates", () => {
  it("opens one stream, and a finished task makes only that task's answers stale", () => {
    const client = start();
    act(() => latest().open());
    act(() =>
      latest().send("7", { type: "task.done", data: { task_id: "t1", state: "succeeded" } }),
    );

    expect(FakeEventSource.made.map((s) => s.url)).toEqual(["/api/v1/live"]);
    expect(stale(client, getGetTaskQueryKey("t1"))).toBe(true);
    expect(stale(client, getGetAccountExportQueryKey("t1"))).toBe(true);
    expect(stale(client, getGetTaskQueryKey("t2"))).toBe(false);
    expect(stale(client, getGetMeQueryKey())).toBe(false);
  });

  it("reloads everything on stream.reset and ignores what it cannot read", () => {
    const client = start();
    act(() => latest().onmessage?.(new MessageEvent("message", { data: "not json" })));
    expect(stale(client, getGetTaskQueryKey("t2"))).toBe(false);

    act(() => latest().send("9", { type: "stream.reset", data: { reason: "too_far_behind" } }));
    expect(stale(client, getGetTaskQueryKey("t2"))).toBe(true);
    expect(stale(client, getGetMeQueryKey())).toBe(true);
  });

  it("says when screens must poll, and after an error answer checks the sign-in and reconnects from the last id", () => {
    vi.useFakeTimers();
    const client = start();
    expect(screen.getByText("Polling")).toBeTruthy();
    act(() => latest().open());
    expect(screen.getByText("Live")).toBeTruthy();
    act(() => latest().send("7", { type: "task.done", data: { task_id: "t2", state: "failed" } }));

    // The browser retries a dropped connection by itself: nothing to do but poll meanwhile.
    act(() => latest().fail(FakeEventSource.CONNECTING));
    expect(screen.getByText("Polling")).toBeTruthy();
    expect(stale(client, getGetMeQueryKey())).toBe(false);

    // After an error answer it gives up for good: ask /me again, then open a new stream later.
    act(() => latest().fail(FakeEventSource.CLOSED));
    expect(stale(client, getGetMeQueryKey())).toBe(true);
    act(() => vi.advanceTimersByTime(60_000));
    expect(FakeEventSource.made.map((s) => s.url)).toEqual([
      "/api/v1/live",
      "/api/v1/live?last_event_id=7",
    ]);
  });

  it("closes the stream when it leaves the page", () => {
    start();
    const source = latest();
    act(() => source.open());
    cleanup();
    expect(source.readyState).toBe(FakeEventSource.CLOSED);
  });
});
