import { describe, expect, it, vi } from "vitest";

import { createShortcuts } from "./shortcuts";

function setup() {
  const actions = {
    openPalette: vi.fn<() => void>(),
    foldSidebar: vi.fn<() => void>(),
    go: vi.fn<(path: string) => void>(),
  };
  let now = 0;
  const handle = createShortcuts(actions, () => now);
  const press = (
    key: string,
    extra: Partial<KeyboardEvent> = {},
    target: Element = document.body,
  ) => {
    const event = new KeyboardEvent("keydown", { key, cancelable: true, ...extra });
    Object.defineProperty(event, "target", { value: target });
    handle(event);
    return event;
  };
  return { actions, press, wait: (ms: number) => (now += ms) };
}

describe("keyboard shortcuts", () => {
  it("opens the palette with Cmd+K or Ctrl+K and folds the sidebar with Cmd+B", () => {
    const { actions, press } = setup();
    expect(press("k", { metaKey: true }).defaultPrevented).toBe(true);
    press("k", { ctrlKey: true });
    press("b", { metaKey: true });
    expect(actions.openPalette).toHaveBeenCalledTimes(2);
    expect(actions.foldSidebar).toHaveBeenCalledTimes(1);
  });

  it("goes to a place with G then T, J, A or M", () => {
    const { actions, press } = setup();
    for (const [key, path] of [
      ["t", "/"],
      ["j", "/jobs"],
      ["a", "/applications"],
      ["m", "/me"],
    ]) {
      press("g");
      press(key!);
      expect(actions.go).toHaveBeenLastCalledWith(path);
    }
    press("g");
    press("x");
    press("j");
    expect(actions.go).toHaveBeenCalledTimes(4);
  });

  it("forgets the G after a second", () => {
    const { actions, press, wait } = setup();
    press("g");
    wait(1500);
    press("j");
    expect(actions.go).not.toHaveBeenCalled();
  });

  it("never fires while the user types in a field", () => {
    const { actions, press } = setup();
    const input = document.createElement("input");
    const editable = document.createElement("div");
    editable.contentEditable = "true";
    for (const target of [
      input,
      document.createElement("textarea"),
      document.createElement("select"),
      editable,
    ]) {
      press("k", { metaKey: true }, target);
      press("g", {}, target);
      press("j", {}, target);
    }
    expect(actions.openPalette).not.toHaveBeenCalled();
    expect(actions.go).not.toHaveBeenCalled();
  });
});
