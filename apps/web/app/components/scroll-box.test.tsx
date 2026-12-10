import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ScrollBox } from "./scroll-box";

// jsdom has no layout: the test sets how wide the content is, and fires the size watcher itself.
let contentWidth = 0;
const watchers: (() => void)[] = [];

function layout(width: number) {
  contentWidth = width;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(390);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(() => contentWidth);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: () => void) {
        watchers.push(callback);
      }
      observe() {}
      disconnect() {}
    },
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  watchers.length = 0;
});

function box() {
  render(
    <ScrollBox label="Offers side by side">
      <table>
        <tbody>
          <tr>
            <td>Fictional row</td>
          </tr>
        </tbody>
      </table>
    </ScrollBox>,
  );
  return screen.getByRole("region", { name: "Offers side by side" });
}

describe("ScrollBox", () => {
  it("is a Tab stop when its table is wider than the box", () => {
    layout(900);
    expect(box().getAttribute("tabindex")).toBe("0");
  });

  it("is no Tab stop when the table fits", () => {
    layout(300);
    expect(box().hasAttribute("tabindex")).toBe(false);
  });

  it("follows the table when it grows later", () => {
    layout(300);
    const region = box();
    contentWidth = 900;
    act(() => watchers.forEach((check) => check()));
    expect(region.getAttribute("tabindex")).toBe("0");
  });
});
