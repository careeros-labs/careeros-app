import { afterEach, describe, expect, it, vi } from "vitest";
import { silentFrame } from "./fake-api";
import { seenByUser } from "./visibility";

type Win = Parameters<typeof seenByUser>[0];

afterEach(() => vi.useRealTimers());

// Real visibility (opacity, covering, clipping) is checked in Chromium by the e2e tests; Node has
// no layout. These cover the two answers that need none.
const element = {} as Element;

describe("seenByUser", () => {
  it("trusts a top-level page: no parent page can hide it", async () => {
    const top: { top?: unknown; IntersectionObserverEntry: { prototype: object } } = {
      IntersectionObserverEntry: { prototype: {} },
    };
    top.top = top;
    await expect(seenByUser(top as Win, element)).resolves.toBe(true);
  });

  it("refuses an embedded frame when the browser cannot tell whether it is visible", async () => {
    const frame = {
      top: {},
      IntersectionObserverEntry: { prototype: {} },
    } as unknown as Win;
    await expect(seenByUser(frame, element)).resolves.toBe(false);
    await expect(seenByUser(null, element)).resolves.toBe(false);
  });

  it("counts an embedded frame as hidden when the browser gives no answer within 2 s", async () => {
    vi.useFakeTimers();
    const { win, disconnect } = silentFrame();
    let seen: boolean | undefined;
    void seenByUser(win, element).then((answer) => (seen = answer));
    await vi.advanceTimersByTimeAsync(1_999);
    expect(seen).toBe(undefined);
    await vi.advanceTimersByTimeAsync(1);
    expect(seen).toBe(false);
    expect(disconnect).toHaveBeenCalled();
  });
});
