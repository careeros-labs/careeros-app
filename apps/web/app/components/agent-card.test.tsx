import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { AgentCard, CARD_TYPES } from "./agent-card-catalog";

afterEach(cleanup);

describe("AgentCard (CO-UX-18)", () => {
  it("has the ten fixed card types", () => {
    expect([...CARD_TYPES].sort()).toEqual(
      [
        "approval",
        "decision",
        "diff",
        "evidence",
        "handoff",
        "job",
        "plan",
        "progress",
        "recap",
        "undo",
      ].sort(),
    );
  });

  it("shows the typed fields as plain text, never as markup", () => {
    render(
      <AgentCard type="job" fields={{ title: "<b>Data Engineer</b>", detail: "Example Bank" }} />,
    );
    expect(screen.getByText("<b>Data Engineer</b>")).toBeTruthy();
    expect(document.querySelector("b")).toBeNull();
  });

  it("draws nothing for a type the catalog does not know", () => {
    const { container } = render(<AgentCard type="script" fields={{ title: "x" }} />);
    expect(container.textContent).toBe("");
  });

  it("ignores fields the card does not have", () => {
    render(
      <AgentCard type="plan" fields={{ title: "Plan", html: "<i>x</i>" } as { title: string }} />,
    );
    expect(screen.queryByText("<i>x</i>")).toBeNull();
  });
});
