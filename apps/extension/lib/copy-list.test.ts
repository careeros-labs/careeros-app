// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { copyList } from "./copy-list";

afterEach(() => vi.restoreAllMocks());

describe("copyList", () => {
  it("lists each profile value with its own Copy button", () => {
    const list = copyList(document, { firstName: "Ravi", email: "ravi@example.com" });
    expect(list.textContent).toMatch(/Email: ravi@example.com/);
    expect(list.textContent).toMatch(/Full name: Ravi/);
    expect(list.querySelector("button[aria-label='Copy Email']")).not.toBeNull();
    expect(list.querySelector("button[aria-label='Copy Phone']")).toBeNull();
  });

  it("copies the value only when the user clicks", async () => {
    const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    const list = copyList(document, { email: "ravi@example.com" });
    expect(write).not.toHaveBeenCalled();
    const button = list.querySelector<HTMLButtonElement>("button[aria-label='Copy Email']");
    button?.click();
    expect(write).toHaveBeenCalledWith("ravi@example.com");
    await vi.waitFor(() => expect(button?.textContent).toBe("Copied"));
  });

  it("shows values as text, never as HTML", () => {
    const list = copyList(document, { currentCompany: "<img src=x onerror=alert(1)>" });
    expect(list.querySelector("img")).toBeNull();
  });
});
