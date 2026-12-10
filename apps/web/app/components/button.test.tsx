import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PrimaryButton } from "./button";

describe("a busy button", () => {
  it("keeps the focus, says it is busy, and ignores clicks and a second submit", () => {
    const clicked = vi.fn<() => void>();
    const submitted = vi.fn<() => void>();
    const form = (busy: boolean) => (
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submitted();
        }}
      >
        <PrimaryButton type="submit" busy={busy} onClick={clicked}>
          Save
        </PrimaryButton>
      </form>
    );
    const { rerender } = render(form(false));
    const button = screen.getByRole("button", { name: "Save" });
    button.focus();

    rerender(form(true));
    // A disabled button loses the focus in Chrome; this one stays a normal, focusable button.
    expect(button.hasAttribute("disabled")).toBe(false);
    expect(button.getAttribute("aria-disabled")).toBe("true");
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    expect(clicked).not.toHaveBeenCalled();
    expect(submitted).not.toHaveBeenCalled();

    rerender(form(false));
    expect(button.hasAttribute("aria-disabled")).toBe(false);
    expect(button.hasAttribute("aria-busy")).toBe(false);
    fireEvent.click(button);
    expect(clicked).toHaveBeenCalledTimes(1);
    expect(submitted).toHaveBeenCalledTimes(1);
  });
});
