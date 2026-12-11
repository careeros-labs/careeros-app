import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { makeRtr } from "../../mocks/network";
import { renderScreens, server } from "../../mocks/test-server";
import { RtrCard } from "./rtr-card";
import { RtrProof } from "./rtr-proof";

// CO-RTR-04: a copy of the signed RTR the user can show or save, if a second vendor or the
// client disputes who submitted first. Fictional data only.
const signed = makeRtr({
  rtr_text:
    "I give Arjun Staffing the right to represent me\nfor Senior Data Engineer at Example Bank.",
});

function proof(rtr = signed) {
  server.use(http.get(`/api/v1/rtr/${rtr.id}`, () => HttpResponse.json(rtr)));
  renderScreens({ "/network/rtr/:rtrId/proof": RtrProof }, `/network/rtr/${rtr.id}/proof`);
}

describe("RTR proof (CO-RTR-04)", () => {
  it("shows the signed text, who, what and when, and says the copy cannot be changed", async () => {
    proof();
    const sheet = await screen.findByRole("article", { name: "RTR proof" });
    for (const text of [
      "Senior Data Engineer",
      "Arjun Staffing",
      "Example Bank",
      "$70/hr · C2C",
      "I give Arjun Staffing the right to represent me",
    ]) {
      expect(sheet.textContent).toContain(text);
    }
    expect(within(sheet).getByText(/^Signed /).textContent).toMatch(/2027/);
    expect(sheet.textContent).toContain("cannot be changed");
  });

  it("says plainly when no RTR text was saved, never making one up", async () => {
    proof(makeRtr({ rtr_text: null }));
    const sheet = await screen.findByRole("article", { name: "RTR proof" });
    expect(sheet.textContent).toContain("No RTR text was saved");
  });

  it("prints or saves as PDF with the browser's own print", async () => {
    // The test browser has no print dialog; a stand-in records the call.
    const print = vi.fn<() => void>();
    vi.stubGlobal("print", print);
    proof();
    fireEvent.click(await screen.findByRole("button", { name: "Print or save as PDF" }));
    expect(print).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });

  it("each RTR card links to its proof", () => {
    renderScreens({ "/": () => <RtrCard rtr={signed} /> }, "/");
    expect(
      screen.getByRole("link", { name: "Proof: Senior Data Engineer" }).getAttribute("href"),
    ).toBe(`/network/rtr/${signed.id}/proof`);
  });

  it("has a plain download link to the proof text file", async () => {
    proof();
    const link = await screen.findByRole("link", { name: "Download proof file (.txt)" });
    expect(link.getAttribute("href")).toBe(`/api/v1/rtr/${signed.id}/proof`);
    expect(link.hasAttribute("download")).toBe(true);
  });
});
