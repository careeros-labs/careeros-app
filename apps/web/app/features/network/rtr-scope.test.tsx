import type { RtrScopeOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { makeRtr } from "../../mocks/network";
import { SCOPE_WAITING, rtrScopeApi } from "../../mocks/rtr-scope";
import { renderScreens, server } from "../../mocks/test-server";
import { RtrScope } from "./rtr-scope";

const rtr = makeRtr({ vendor: "Apex Staffing", rtr_text: "Any position with any of our clients." });
// The vendor's name sits in its own <bdi>, so the whole line is matched.
const counts = (text: string) =>
  screen.getByText((_, el) => el?.tagName === "P" && el.textContent === text);

function api(state: RtrScopeOut = SCOPE_WAITING) {
  const fake = rtrScopeApi(state);
  server.use(...fake.handlers);
  renderScreens({ "/network": () => <RtrScope rtr={rtr} /> }, "/network");
  return fake.calls;
}

describe("RTR scope and vendor confirmation", () => {
  it("loads nothing until opened, then shows the reasons and wording to copy", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const calls = api();
    const open = screen.getByRole("button", { name: "Scope and vendor confirmation" });
    expect(calls.reads).toBe(0);

    fireEvent.click(open);

    expect(await screen.findByText(/no job or req number/)).toBeTruthy();
    // The RTR is already signed, so the advice is for the next one.
    expect(screen.getByText(/For your next RTR with this vendor/)).toBeTruthy();
    expect(screen.queryByText(/Before you sign/)).toBeNull();
    expect(screen.getByText(/no end date or time limit/)).toBeTruthy();
    const wording = screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Narrower wording/ });
    expect(wording.value).toContain("only for Example Bank");
    const draft = screen.getByRole<HTMLTextAreaElement>("textbox", { name: /Ask the vendor/ });
    expect(draft.value).toBe(SCOPE_WAITING.confirmation_draft);
    fireEvent.click(screen.getAllByRole("button", { name: "Copy" })[1]!);
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(SCOPE_WAITING.confirmation_draft));
    expect(screen.getByText("Waiting for the vendor to confirm.")).toBeTruthy();
    expect(counts("Apex Staffing: 0 of 2 active RTRs confirmed")).toBeTruthy();
  });

  it("marks the vendor's confirmation with its date, and can go back to waiting", async () => {
    const calls = api();
    fireEvent.click(screen.getByRole("button", { name: "Scope and vendor confirmation" }));

    fireEvent.click(await screen.findByRole("button", { name: "Vendor confirmed" }));

    expect(await screen.findByText(/^Vendor confirmed on \d{1,2} \w{3} \d{4}\.$/)).toBeTruthy();
    expect(counts("Apex Staffing: 1 of 2 active RTRs confirmed")).toBeTruthy();
    expect(calls.confirms).toEqual([{}]);
    fireEvent.click(screen.getByRole("button", { name: "Back to waiting" }));
    expect(await screen.findByText("Waiting for the vendor to confirm.")).toBeTruthy();
    expect(calls.undos).toBe(1);
  });

  it("says so when no RTR text was saved", async () => {
    api({ ...SCOPE_WAITING, check: null });
    fireEvent.click(screen.getByRole("button", { name: "Scope and vendor confirmation" }));
    expect(await screen.findByText(/No RTR text saved/)).toBeTruthy();
  });

  it("says a narrow RTR has no open ends, with no wording to copy", async () => {
    api({ ...SCOPE_WAITING, check: { warnings: [], suggested_wording: null } });
    fireEvent.click(screen.getByRole("button", { name: "Scope and vendor confirmation" }));
    expect(
      await screen.findByText(/names one client, a req number, a rate and an end/),
    ).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /Narrower wording/ })).toBeNull();
  });
});
