import { describe, expect, it } from "vitest";
import { seenByUser } from "./visibility";

type Win = Parameters<typeof seenByUser>[0];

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
});
