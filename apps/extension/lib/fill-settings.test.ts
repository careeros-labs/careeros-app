// @vitest-environment happy-dom
import { PROFILE_LABELS } from "@careeros/fill-core";
import { describe, expect, it, vi } from "vitest";
import { loadSwitches, parseSwitches, saveSwitches, showSettings } from "./fill-settings";

function fakeStore() {
  const data: Record<string, unknown> = {};
  return {
    data,
    get: async (key: string) => ({ [key]: data[key] }),
    set: async (items: Record<string, unknown>) => {
      Object.assign(data, items);
    },
  };
}

describe("field switches in storage", () => {
  it("keeps only known profile fields and known choices", () => {
    expect(
      parseSwitches({
        email: "never",
        phone: "ask",
        password: "fill",
        city: "maybe",
        toString: "fill",
      }),
    ).toEqual({ email: "never", phone: "ask" });
    expect(parseSwitches("junk")).toEqual({});
    expect(parseSwitches(undefined)).toEqual({});
  });

  it("saves and loads the switches", async () => {
    const store = fakeStore();
    await saveSwitches(store, { email: "never" });
    await expect(loadSwitches(store)).resolves.toEqual({ email: "never" });
  });
});

describe("Fill settings view", () => {
  it("shows one labelled choice per profile field, and nothing else", () => {
    const box = document.createElement("div");
    showSettings(box, { email: "ask" }, () => undefined);
    const selects = [...box.querySelectorAll("select")];
    expect(selects.map((s) => s.name)).toEqual(Object.keys(PROFILE_LABELS));
    expect(box.querySelector<HTMLSelectElement>("select[name=email]")?.value).toBe("ask");
    expect(box.querySelector<HTMLSelectElement>("select[name=phone]")?.value).toBe("fill");
    expect(box.querySelector("label[for=switch-email]")?.textContent).toBe("Email");
  });

  it("reports the new switches when the user changes one", () => {
    const box = document.createElement("div");
    const changed = vi.fn<(next: object) => void>();
    showSettings(box, { phone: "ask" }, changed);
    const email = box.querySelector<HTMLSelectElement>("select[name=email]");
    if (!email) throw new Error("no email select");
    email.value = "never";
    email.dispatchEvent(new Event("change"));
    expect(changed).toHaveBeenCalledWith({ phone: "ask", email: "never" });
  });
});
