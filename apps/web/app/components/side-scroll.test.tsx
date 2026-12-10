import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SideScroll } from "./side-scroll";

afterEach(cleanup);

/** happy-dom does no layout, so the test sets the sizes a 390 px phone would give. */
function sized(box: HTMLElement, scrollWidth: number, clientWidth: number, scrollLeft = 0) {
  Object.defineProperty(box, "scrollWidth", { configurable: true, value: scrollWidth });
  Object.defineProperty(box, "clientWidth", { configurable: true, value: clientWidth });
  Object.defineProperty(box, "scrollLeft", { configurable: true, value: scrollLeft });
}

function row() {
  render(
    <SideScroll>
      <button type="button">C2C</button>
      <button type="button">Board</button>
    </SideScroll>,
  );
  // The buttons sit in one content wrapper inside the scrolling box.
  return screen.getByRole("button", { name: "C2C" }).parentElement!.parentElement!;
}

const hint = () => document.querySelector("[data-more-hint]");

describe("Side scroll", () => {
  it("f3_shows_a_more_hint_while_part_of_the_row_is_off_screen", () => {
    const box = row();
    sized(box, 582, 358);
    act(() => void fireEvent.scroll(box));
    expect(hint()).toBeTruthy();
    expect(hint()?.getAttribute("aria-hidden")).toBe("true"); // the buttons are all still in the tab order
  });

  it("f3_the_hint_goes_once_the_end_is_in_view", () => {
    const box = row();
    sized(box, 582, 358, 224);
    act(() => void fireEvent.scroll(box));
    expect(hint()).toBeNull();
  });

  it("f3_a_row_that_fits_has_no_hint", () => {
    const box = row();
    sized(box, 300, 358);
    act(() => void fireEvent.scroll(box));
    expect(hint()).toBeNull();
  });

  it("f3_watches_the_children_too_so_late_content_updates_the_hint", () => {
    const watched: Element[] = [];
    const real = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe(target: Element) {
        watched.push(target);
      }
      disconnect() {}
      unobserve() {}
    } as unknown as typeof ResizeObserver;
    try {
      const box = row();
      // Content swapped in later grows the one wrapper, not the box: that wrapper is watched.
      const content = screen.getByRole("button", { name: "C2C" }).parentElement!;
      expect(content.parentElement).toBe(box);
      expect(watched).toEqual([box, content]);
    } finally {
      globalThis.ResizeObserver = real;
    }
  });
});
