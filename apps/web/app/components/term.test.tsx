import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GLOSSARY } from "../lib/glossary";
import { Term } from "./term";

function explanation(button: HTMLElement) {
  const id = button.getAttribute("popovertarget");
  return id ? document.getElementById(id) : null;
}

describe("Term", () => {
  it("explains the 12 contract-search words in one or two short sentences with an example", () => {
    expect(Object.keys(GLOSSARY).sort()).toEqual(
      [
        "1099",
        "ATS",
        "C2C",
        "E-Verify",
        "RTR",
        "W2",
        "end client",
        "fit score",
        "follow-up",
        "ghosted",
        "prime vendor",
        "vendor",
      ].sort(),
    );
    for (const { meaning, example } of Object.values(GLOSSARY)) {
      expect(meaning.split(/(?<=\.) /).length).toBeLessThanOrEqual(2);
      expect(meaning.split(" ").length).toBeLessThanOrEqual(30);
      expect(example).not.toBe("");
    }
  });

  it("is a button with the word as its name that opens the meaning in a popover", () => {
    render(<Term word="C2C" />);
    const button = screen.getByRole("button", { name: "C2C" });
    const pop = explanation(button);
    expect(pop?.hasAttribute("popover")).toBe(true);
    expect(pop?.textContent).toBe(
      "C2C: Corp-to-corp: you bill through your own company, not as an employee. Your company handles your tax. " +
        "Example: You bill $70 an hour; your company pays the taxes.",
    );
  });

  it("can show other words on the page, and keeps the meaning out of the sentence around it", () => {
    render(
      <p>
        Moved to <Term word="ghosted">No reply</Term>
      </p>,
    );
    const button = screen.getByRole("button", { name: "No reply" });
    expect(explanation(button)?.textContent).toContain("ghosted: ");
    expect(button.closest("p")?.textContent).toBe("Moved to No reply");
  });
});
