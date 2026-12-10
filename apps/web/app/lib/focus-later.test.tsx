import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { focusOnOpen, useAskFirst } from "./focus-later";

function DeleteThing() {
  const ask = useAskFirst();
  return ask.asking ? (
    <>
      <button type="button" onKeyDown={ask.keepOnEscape}>
        Yes, delete
      </button>
      <button type="button" ref={focusOnOpen} onClick={ask.keep} onKeyDown={ask.keepOnEscape}>
        Keep it
      </button>
    </>
  ) : (
    <button type="button" ref={ask.askRef} onClick={ask.ask}>
      Delete
    </button>
  );
}

describe("useAskFirst", () => {
  it("puts the focus on Keep it, and Keep it or Escape gives it back to Delete", () => {
    render(<DeleteThing />);
    // Nothing takes the focus on the first show.
    expect(document.activeElement).toBe(document.body);

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("button", { name: "Keep it" })).toBe(document.activeElement);

    fireEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.getByRole("button", { name: "Delete" })).toBe(document.activeElement);

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.keyDown(screen.getByRole("button", { name: "Yes, delete" }), { key: "Escape" });
    expect(screen.getByRole("button", { name: "Delete" })).toBe(document.activeElement);
  });
});
