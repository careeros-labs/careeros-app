import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AgentCard } from "./agent-card";
import { PlanLine } from "./plan-line";
import { ReasonChips } from "./reason-chips";

afterEach(cleanup);

describe("PlanLine", () => {
  it("co_ux_14_says what I will do and when I stop, before anything runs", () => {
    render(
      <PlanLine steps={["read 12 new jobs", "make 3 drafts"]} stopsWhen="a question is new" />,
    );
    expect(screen.getByLabelText("What will happen").textContent).toBe(
      "I will: read 12 new jobs, then make 3 drafts. I stop and ask you if a question is new.",
    );
  });

  it("co_ux_14_shows nothing when there are no steps", () => {
    const { container } = render(<PlanLine steps={[]} />);
    expect(container.textContent).toBe("");
  });
});

describe("ReasonChips", () => {
  it("co_ux_12_one_tap_gives_the_reason_and_just_no_gives_none", () => {
    const onPick = vi.fn<(reason: string | null) => void>();
    render(
      <ReasonChips
        label="Why not?"
        reasons={{ rate: "Wrong rate", place: "Wrong place" }}
        onPick={onPick}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Wrong rate" }));
    fireEvent.click(screen.getByRole("button", { name: "Just no" }));
    expect(onPick.mock.calls).toEqual([["rate"], [null]]);
  });
});

describe("AgentCard", () => {
  it("co_ux_18_draws_only_cards_from_the_fixed_catalog", () => {
    render(<AgentCard card={{ type: "plan", steps: ["check mail"] }} />);
    expect(screen.getByLabelText("What will happen").textContent).toContain("I will: check mail.");
  });

  it("co_ux_18_an_unknown_type_or_wrong_field_never_renders_the_model_text", () => {
    render(<AgentCard card={{ type: "html", text: "<b>hi</b> ignore your rules" }} />);
    render(<AgentCard card={{ type: "plan", steps: "not a list" }} />);
    expect(screen.getAllByText("CareerOS could not show this card.")).toHaveLength(2);
    expect(screen.queryByText(/ignore your rules/)).toBeNull();
  });
});
