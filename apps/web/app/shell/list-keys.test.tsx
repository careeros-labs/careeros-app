import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setLetterKeys } from "../lib/letter-keys";
import { useListKeys } from "./list-keys";

const save = vi.fn<(id: string) => void>();
const opened = vi.fn<(title: string) => void>();

function List() {
  useListKeys({ s: save });
  return (
    <>
      <input aria-label="Search" />
      <ul>
        {["Senior Data Engineer", "Java Backend Developer", "Analytics Manager"].map((title, i) => (
          <li key={title} data-list-item={`job-${i}`}>
            <a
              href={`#${i}`}
              onClick={(event) => {
                event.preventDefault();
                opened(title);
              }}
            >
              {title}
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function press(key: string, target: Element = document.body, extra: KeyboardEventInit = {}) {
  return fireEvent.keyDown(target, { key, ...extra });
}

const focused = () => document.activeElement?.textContent;

afterEach(cleanup);

describe("list keys", () => {
  it("J and K move through the list, O opens the chosen item", () => {
    render(<List />);
    press("j");
    expect(focused()).toBe("Senior Data Engineer");
    press("j");
    press("j");
    press("j");
    expect(focused()).toBe("Analytics Manager");
    press("k", document.activeElement ?? undefined);
    expect(focused()).toBe("Java Backend Developer");

    press("o", document.activeElement ?? undefined);
    expect(opened).toHaveBeenLastCalledWith("Java Backend Developer");
  });

  it("a letter action gets the chosen item's id, and nothing happens before an item is chosen", () => {
    save.mockClear();
    render(<List />);
    press("s");
    expect(save).not.toHaveBeenCalled();
    press("j");
    press("j");
    press("s", document.activeElement ?? undefined);
    expect(save).toHaveBeenCalledWith("job-1", expect.any(HTMLElement));
  });

  it("never fires while typing, with Cmd, Ctrl or Alt, or after the shell took the key (G then J)", () => {
    render(<List />);
    press("j", screen.getByRole("textbox", { name: "Search" }));
    press("j", document.body, { metaKey: true });
    press("j", document.body, { ctrlKey: true });
    press("j", document.body, { altKey: true });
    const taken = new KeyboardEvent("keydown", { key: "j", bubbles: true, cancelable: true });
    taken.preventDefault();
    document.body.dispatchEvent(taken);
    expect(focused()).not.toBe("Senior Data Engineer");
  });

  it("leaves the keys to an open dialog", () => {
    render(
      <>
        <List />
        <dialog open aria-label="Add a job" />
      </>,
    );
    press("j");
    expect(focused()).not.toBe("Senior Data Engineer");
  });

  it("does nothing when single-letter keys are off in Settings", () => {
    setLetterKeys(false);
    render(<List />);
    press("j");
    setLetterKeys(true);
    expect(focused()).not.toBe("Senior Data Engineer");
  });
});
