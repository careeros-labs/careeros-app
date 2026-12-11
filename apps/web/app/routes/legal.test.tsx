import { cleanup, render, screen } from "@testing-library/react";
import { createRoutesStub } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import Legal from "./legal";

afterEach(cleanup);

// The pages are frames only: the owner (and a lawyer) approve the words before anything is final.
function open(id: "terms" | "privacy" | "privacy-contact", path: string) {
  const Stub = createRoutesStub([{ path, id, Component: Legal }]);
  render(<Stub initialEntries={[path]} />);
}

describe("Terms, Privacy and the privacy contact (frames until the owner's text)", () => {
  it.each([
    ["terms", "/terms", "Terms"],
    ["privacy", "/privacy", "Privacy notice"],
    ["privacy-contact", "/privacy/contact", "Privacy contact and complaints"],
  ] as const)("%s says plainly it is a draft, not yet approved", (id, path, title) => {
    open(id, path);
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain("Draft, not yet approved");
  });

  it("the privacy notice has the parts the book asks for, each waiting for approved text", () => {
    open("privacy", "/privacy");
    for (const part of [
      "What CareerOS keeps",
      "Gmail data (Google Limited Use)",
      "Work status is sensitive",
      "Where your data is kept",
      "See, download or delete your data",
      "Who to contact",
    ]) {
      expect(screen.getByRole("heading", { level: 2, name: part })).toBeTruthy();
    }
    expect(
      screen.getByRole("link", { name: "Privacy contact and complaints" }).getAttribute("href"),
    ).toBe("/privacy/contact");
  });

  it("the terms say CareerOS takes no fee for a job and promises no job (CO-LEGAL-05, 06)", () => {
    open("terms", "/terms");
    expect(
      screen.getByRole("heading", { level: 2, name: "No fee for getting a job" }),
    ).toBeTruthy();
    expect(screen.getByRole("heading", { level: 2, name: "No promise of a job" })).toBeTruthy();
    expect(screen.getByText(/takes no money for a job, an interview or a placement/)).toBeTruthy();
  });

  it("the contact page never invents a person: it shows placeholders for the name and email", () => {
    open("privacy-contact", "/privacy/contact");
    expect(screen.getByText(/\[name to be filled by the owner\]/)).toBeTruthy();
    expect(screen.getByText(/\[email to be filled by the owner\]/)).toBeTruthy();
    expect(screen.getByText(/has not named the privacy contact yet/)).toBeTruthy();
  });
});
