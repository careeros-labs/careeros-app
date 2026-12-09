import { beforeEach, describe, expect, it } from "vitest";

import { applyStoredTheme, setTheme, storedTheme } from "./theme";

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("theme", () => {
  it("follows the system by default", () => {
    expect(storedTheme()).toBe("system");
    applyStoredTheme();
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it("sets data-theme on <html> and remembers it on this device", () => {
    setTheme("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    delete document.documentElement.dataset.theme;
    applyStoredTheme();
    expect(document.documentElement.dataset.theme).toBe("dark");

    setTheme("system");
    expect(document.documentElement.dataset.theme).toBeUndefined();
    expect(storedTheme()).toBe("system");
  });

  it("ignores a stored value it does not know", () => {
    localStorage.setItem("careeros.theme", "neon");
    expect(storedTheme()).toBe("system");
  });
});
