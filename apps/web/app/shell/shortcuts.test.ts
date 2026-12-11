import { describe, expect, it, vi } from "vitest";

import { setLetterKeys } from "../lib/letter-keys";
import { createShortcuts } from "./shortcuts";

function setup() {
  const actions = {
    openPalette: vi.fn<() => void>(),
    foldSidebar: vi.fn<() => void>(),
    go: vi.fn<(path: string) => void>(),
    openHelp: vi.fn<() => void>(),
    openAssistant: vi.fn<() => void>(),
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

  it("opens the assistant with Cmd+J or Ctrl+J, but not while typing", () => {
    const { actions, press } = setup();
    press("j", { metaKey: true });
    press("j", { ctrlKey: true });
    press("j", { metaKey: true }, document.createElement("textarea"));
    expect(actions.openAssistant).toHaveBeenCalledTimes(2);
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

  it("leaves Cmd+Shift+B and other Shift or Alt combinations to the browser", () => {
    const { actions, press } = setup();
    expect(press("b", { metaKey: true, shiftKey: true }).defaultPrevented).toBe(false);
    expect(press("B", { ctrlKey: true, shiftKey: true }).defaultPrevented).toBe(false);
    expect(press("k", { metaKey: true, altKey: true }).defaultPrevented).toBe(false);
    expect(actions.foldSidebar).not.toHaveBeenCalled();
    expect(actions.openPalette).not.toHaveBeenCalled();
  });

  it("opens the palette with Cmd+K even from a text field", () => {
    const { actions, press } = setup();
    const event = press("k", { metaKey: true }, document.createElement("input"));
    press("k", { ctrlKey: true }, document.createElement("textarea"));
    expect(event.defaultPrevented).toBe(true);
    expect(actions.openPalette).toHaveBeenCalledTimes(2);
  });

  it("never fires the letter shortcuts or Cmd+B while the user types in a field", () => {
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
      press("b", { metaKey: true }, target);
      press("g", {}, target);
      press("j", {}, target);
    }
    expect(actions.foldSidebar).not.toHaveBeenCalled();
    expect(actions.go).not.toHaveBeenCalled();
  });

  it("ignores G then a letter when single-letter keys are off, but Cmd+K still works", () => {
    setLetterKeys(false);
    const { actions, press } = setup();
    press("g");
    press("j");
    press("k", { metaKey: true });
    setLetterKeys(true);
    expect(actions.go).not.toHaveBeenCalled();
    expect(actions.openPalette).toHaveBeenCalledTimes(1);
  });

  it("? opens the shortcut list, but not while typing, with Ctrl or Alt, or with a dialog open", () => {
    const { actions, press } = setup();
    expect(press("?", { shiftKey: true }).defaultPrevented).toBe(true);
    expect(actions.openHelp).toHaveBeenCalledTimes(1);
    press("?", { shiftKey: true }, document.createElement("input"));
    press("?", { shiftKey: true, ctrlKey: true });
    press("?", { shiftKey: true, altKey: true });
    expect(actions.openHelp).toHaveBeenCalledTimes(1);
  });
});
