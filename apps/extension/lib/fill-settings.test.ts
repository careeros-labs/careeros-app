// @vitest-environment happy-dom
import { PROFILE_LABELS } from "@careeros/fill-core";
import { describe, expect, it, vi } from "vitest";
import { loadSwitches, parseSwitches, saveSwitches, showSettings } from "./fill-settings";

describe("field switches through the worker", () => {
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

  it("co_prof_07_loads_and_saves_the_switches_through_one_worker_message", async () => {
    const send = vi.fn<(message: object) => Promise<unknown>>();
    send.mockResolvedValueOnce({ ok: true, switches: { email: "never", password: "never" } });
    await expect(loadSwitches(send)).resolves.toEqual({ email: "never" });
    expect(send).toHaveBeenCalledWith({ type: "fill-switches" });
    send.mockResolvedValueOnce({ ok: true, switches: { email: "ask" } });
    await expect(saveSwitches(send, { email: "ask" })).resolves.toBe(true);
    expect(send).toHaveBeenLastCalledWith({ type: "fill-switches", switches: { email: "ask" } });
    send.mockResolvedValueOnce({ ok: false });
    await expect(saveSwitches(send, { email: "ask" })).resolves.toBe(false);
    send.mockResolvedValueOnce(undefined);
    await expect(loadSwitches(send)).rejects.toThrow("no switches");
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
