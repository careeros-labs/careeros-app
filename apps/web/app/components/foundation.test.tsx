import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SEVEN_PLACES } from "../shell/places-seven";
import { AutomaticItemCard } from "./automatic-item-card";
import { ClockStrip } from "./clock-strip";
import { FoundationJobCard, type FoundationJob } from "./job-card-f";
import { certaintyWord, TruthTag } from "./truth-tag";
import { UndoToast } from "./undo-toast";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("TruthTag", () => {
  it("always has a word and a border style, not just colour", () => {
    render(
      <>
        <TruthTag kind="fact" source="from the posting" />
        <TruthTag kind="estimate" />
        <TruthTag kind="unknown" />
      </>,
    );
    expect(screen.getByText("from the posting").className).toContain("border-solid");
    expect(screen.getByText("estimate").className).toContain("border-dashed");
    expect(screen.getByText("not stated").className).toContain("border-dotted");
  });
  it("says Sure only for the person's own data", () => {
    expect(certaintyWord("fact", true)).toBe("Sure");
    expect(certaintyWord("fact", false)).toBe("Fairly sure");
    expect(certaintyWord("estimate", true)).toBe("estimate");
  });
});

function card(over = {}) {
  const props = {
    status: "prepared" as const,
    what: "Reply to Meera",
    why: "She asked about your rate",
    source: "Email from Meera, 9 Dec",
    certainty: { kind: "fact" as const, ownData: false },
    ifNothing: "Nothing is sent.",
    ...over,
  };
  return <AutomaticItemCard {...props} />;
}

describe("AutomaticItemCard", () => {
  it("co_ux_16_says before the action whether it can be undone, and until when", () => {
    const onUndo = vi.fn<() => void>();
    render(card({ status: undefined, undo: { until: "5:30 PM", onUndo } }));
    expect(screen.getByText("Undo:").nextElementSibling?.textContent).toBe("until 5:30 PM");
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(onUndo).toHaveBeenCalledOnce();
    // No status: an item that is not a message has no Send.
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
    cleanup();

    render(card({ status: undefined, undo: { onUndo, text: "Undo skip" } }));
    expect(screen.getByText("Undo:").nextElementSibling?.textContent).toBe("you can undo this");
    expect(screen.getByRole("button", { name: "Undo skip" })).toBeTruthy();
    cleanup();

    render(card({ status: undefined, undo: { cannot: "a closed run stays closed" } }));
    expect(screen.getByText("Undo:").nextElementSibling?.textContent).toBe(
      "Cannot undo: a closed run stays closed.",
    );
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("shows what, why, source, how sure and what happens if you do nothing", () => {
    render(card());
    for (const t of [
      "Reply to Meera",
      "She asked about your rate",
      "Email from Meera, 9 Dec",
      "Fairly sure",
      "Nothing is sent.",
    ])
      expect(screen.getByText(new RegExp(t))).toBeTruthy();
  });
  it("counts down from 30 s with Undo, then says Sent with the real time and no Undo", () => {
    const sentAt = new Date(2026, 11, 10, 14, 5);
    const onSent = vi.fn<() => void>();
    const onUndo = vi.fn<() => void>();
    const { rerender } = render(card({ status: "sending", seconds: 30, onSent, onUndo }));
    expect(screen.getByText("Sending in 30 s")).toBeTruthy();
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByText("Sending in 27 s")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(onUndo).toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(30000);
    });
    expect(onSent).toHaveBeenCalledTimes(1);
    rerender(card({ status: "sent", sentAt }));
    expect(screen.getByText(/Sent 2:05/)).toBeTruthy();
    expect(screen.getByText("Sent. It can't be unsent.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });
  it("labels an AI draft, lists where each fact came from, and keeps typed text", () => {
    const draft = { text: "Hi", facts: [{ fact: "Rate $70/h", from: "your profile" }] };
    const { rerender } = render(card({ draft }));
    expect(screen.getByText("Draft by CareerOS AI")).toBeTruthy();
    expect(screen.getByText(/Rate \$70\/h/).textContent).toContain("your profile");
    fireEvent.change(screen.getByRole("textbox", { name: "Draft text" }), {
      target: { value: "Hi Meera" },
    });
    rerender(card({ status: "sending", seconds: 30, draft }));
    const box = screen.getByRole("textbox", { name: "Draft text" }) as HTMLTextAreaElement;
    expect(box.value).toBe("Hi Meera");
  });
});

describe("UndoToast", () => {
  it("puts the countdown in the label, is polite, does not take focus, and expires", () => {
    const onUndo = vi.fn<() => void>();
    const onExpire = vi.fn<() => void>();
    render(<UndoToast message="Passed" seconds={29} onUndo={onUndo} onExpire={onExpire} />);
    expect(screen.getByRole("status").getAttribute("aria-live")).toBe("polite");
    const btn = screen.getByRole("button", { name: "Undo (29 s)" });
    expect(btn.className).toContain("whitespace-nowrap");
    expect(document.activeElement).toBe(document.body);
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    expect(screen.getByRole("button", { name: "Undo (27 s)" })).toBeTruthy();
    fireEvent.click(btn);
    expect(onUndo).toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(30000);
    });
    expect(onExpire).toHaveBeenCalledTimes(1);
  });
});

const job: FoundationJob = {
  title: "Senior Java Developer",
  company: "Example Bank",
  employerType: "agency",
  cities: ["Austin, TX", "Dallas, TX", "Remote"],
  taxTag: "C2C",
  pay: { text: "$70-80/h", source: "from the posting" },
  freshness: "First seen 2 days ago (earliest copy)",
  match: { score: 82, word: "Strong" },
};

describe("FoundationJobCard", () => {
  it("shows the facts, +N more cities, and the match as an estimate", () => {
    render(<FoundationJobCard job={job} />);
    expect(screen.getByText("Staffing agency")).toBeTruthy();
    expect(screen.getByText("Austin, TX +2 more")).toBeTruthy();
    expect(screen.getByText("C2C")).toBeTruthy();
    expect(screen.getByText("from the posting")).toBeTruthy();
    expect(screen.getByText("82 · Strong · estimate")).toBeTruthy();
  });
  it("is honest when pay or match is unknown", () => {
    render(<FoundationJobCard job={{ ...job, pay: undefined, match: undefined }} />);
    expect(screen.getByText("Pay not stated")).toBeTruthy();
    expect(screen.getByText("Add skills to see your match")).toBeTruthy();
  });
  it("has Save, Pass and Details inside the card, with Undo for save", () => {
    const onSave = vi.fn<() => void>();
    render(<FoundationJobCard job={job} onSave={onSave} />);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /^Undo \(\d+ s\)$/ }));
    expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Pass" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Details" })).toBeTruthy();
  });
  it("is disabled with the reason when not open to the person", () => {
    render(<FoundationJobCard job={{ ...job, closedReason: "US citizens only" }} />);
    // Said once, with the posting's words, where the score would be.
    const said = screen.getAllByText(/Not open to you/);
    expect(said).toHaveLength(1);
    expect(said[0]!.textContent).toBe("Not open to you: “US citizens only”");
    expect(said[0]!.closest("p")?.textContent).toBe("— Not open to you: “US citizens only”");
    expect(screen.getByRole("button", { name: "Save" }).hasAttribute("disabled")).toBe(true);
  });
});

describe("ClockStrip", () => {
  const wrap = (el: ReactNode) => render(<MemoryRouter>{el}</MemoryRouter>);
  it("renders nothing without a clock", () => {
    const { container } = wrap(<ClockStrip />);
    expect(container.textContent).toBe("");
  });
  it("shows days left as an estimate and links to the clock page", () => {
    wrap(
      <ClockStrip
        clock={{ name: "H-1B grace", daysLeft: 15, totalDays: 60, href: "/me/status" }}
      />,
    );
    expect(screen.getByText("H-1B grace: 15 of 60 days left · estimate")).toBeTruthy();
    expect(screen.getByRole("link").getAttribute("href")).toBe("/me/status");
  });
  it("shows ? and asks for the start date when unknown", () => {
    wrap(<ClockStrip clock={{ name: "H-1B grace", totalDays: 60, href: "/me/status" }} />);
    expect(screen.getByText("H-1B grace: ? of 60 days left · add your start date")).toBeTruthy();
  });
});

describe("review fixes", () => {
  it("sends the edited draft text, not the original", () => {
    const onSend = vi.fn<(text: string) => void>();
    render(card({ draft: { text: "Hi", facts: [] }, onSend }));
    fireEvent.change(screen.getByRole("textbox", { name: "Draft text" }), {
      target: { value: "Hi Meera" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(onSend).toHaveBeenCalledWith("Hi Meera");
  });
  it("hides 'If you do nothing' once sent", () => {
    render(card({ status: "sent", sentAt: new Date(2026, 11, 10, 14, 5) }));
    expect(screen.queryByText(/If you do nothing/)).toBeNull();
  });
  it("a closed job shows no score", () => {
    render(<FoundationJobCard job={{ ...job, closedReason: "US citizens only" }} />);
    expect(screen.queryByText(/82/)).toBeNull();
  });
  it("applied and not-selected jobs show the state and no Save or Pass", () => {
    const { rerender } = render(<FoundationJobCard job={{ ...job, application: "applied" }} />);
    expect(screen.getByText("Applied")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Pass" })).toBeNull();
    rerender(<FoundationJobCard job={{ ...job, application: "not_selected" }} />);
    expect(screen.getByText("Not selected")).toBeTruthy();
  });
  it("tax tags use the tag tokens", () => {
    render(<FoundationJobCard job={job} />);
    expect(screen.getByText("C2C").className).toContain("text-tag-c2c");
  });
  it("has a Check level for unsure matches", () => {
    expect(certaintyWord("fact", false, true)).toBe("Check");
  });
  it("the clock strip takes its own missing-date words", () => {
    render(
      <MemoryRouter>
        <ClockStrip
          clock={{
            name: "H-1B grace",
            totalDays: 60,
            href: "/x",
            missing: "add your last work day",
          }}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(/add your last work day/)).toBeTruthy();
  });
});

describe("SEVEN_PLACES", () => {
  it("is the 7 places, then Settings at the bottom", () => {
    expect(SEVEN_PLACES.map((p) => p.label)).toEqual([
      "Today",
      "Jobs",
      "Applications",
      "Inbox",
      "Network",
      "Money",
      "Me",
      "Settings",
    ]);
  });
});
