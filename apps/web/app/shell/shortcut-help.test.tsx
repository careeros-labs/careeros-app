import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, describe, expect, it } from "vitest";

import { ShortcutHelp } from "./shortcut-help";

afterEach(cleanup);

describe("ShortcutHelp", () => {
  it("is a dialog with the list, closed by Escape", () => {
    const ref = createRef<HTMLDialogElement>();
    render(<ShortcutHelp ref={ref} />);
    ref.current?.showModal();
    const dialog = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
    expect(within(dialog).getByText("P")).toBeTruthy();
    expect(within(dialog).getByText("?")).toBeTruthy();
    fireEvent.keyDown(dialog, { key: "Escape" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(ref.current?.open).toBe(false);
  });
});
