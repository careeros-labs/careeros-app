import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { focusAfterRemove, focusOnOpen, useAskFirst } from "./focus-later";

afterEach(cleanup);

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

describe("focusAfterRemove", () => {
  function list(count: number) {
    render(
      <section>
        <h2 tabIndex={-1}>Stories</h2>
        <ul>
          {Array.from({ length: count }, (_, n) => (
            <li key={n}>
              <a href={`#story-${n}`}>Open story {n}</a>
              <button type="button">Delete story {n}</button>
            </li>
          ))}
        </ul>
      </section>,
    );
    const item = (n: number) => screen.getByRole("link", { name: `Open story ${n}` });
    return { item, heading: screen.getByRole("heading", { name: "Stories" }) };
  }

  it("moves the focus to the next item's first control", () => {
    const { item, heading } = list(3);
    focusAfterRemove(item(1).closest("li"), heading);
    expect(document.activeElement).toBe(item(2));
  });

  it("moves it to the previous item when the last one goes", () => {
    const { item, heading } = list(3);
    focusAfterRemove(item(2).closest("li"), heading);
    expect(document.activeElement).toBe(item(1));
  });

  it("moves it to the fallback when the only item goes", () => {
    const { item, heading } = list(1);
    focusAfterRemove(item(0).closest("li"), heading);
    expect(document.activeElement).toBe(heading);
  });
});
