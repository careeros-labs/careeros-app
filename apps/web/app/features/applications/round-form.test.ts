import { describe, expect, it } from "vitest";

import { makeRound } from "../../mocks/rounds";
import { blankFields, fieldsOf, outcomeLocked, readRoundForm } from "./round-form";

const now = new Date("2027-03-10T12:00:00Z");

function fields(overrides: Partial<ReturnType<typeof blankFields>> = {}) {
  return { ...blankFields("America/Chicago"), ...overrides };
}

describe("readRoundForm", () => {
  it("turns the boxes into a round with UTC times and empty boxes as null", () => {
    const result = readRoundForm(
      fields({
        round_type: "client_technical",
        format: "video",
        starts: "2027-03-16T10:00",
        ends: "2027-03-16T11:00",
        with_whom: "Lina",
        meeting_link: "https://meet.example.com/abc",
      }),
      now,
    );

    expect(result).toEqual({
      data: {
        round_type: "client_technical",
        format: "video",
        starts_at: new Date("2027-03-16T10:00").toISOString(),
        ends_at: new Date("2027-03-16T11:00").toISOString(),
        other_tz: "America/Chicago",
        outcome: "pending",
        with_whom: "Lina",
        location: null,
        meeting_link: "https://meet.example.com/abc",
        notes: null,
      },
    });
  });

  it("asks for the round type and the start", () => {
    expect(readRoundForm(fields(), now)).toEqual({
      errors: {
        round_type: "Choose the round type.",
        starts: "Pick the start date and time.",
      },
    });
  });

  it("refuses an end before the start and a link that is not http(s)", () => {
    const result = readRoundForm(
      fields({
        round_type: "hr_final",
        starts: "2027-03-16T10:00",
        ends: "2027-03-16T09:00",
        meeting_link: "javascript:alert(1)",
      }),
      now,
    );
    expect(result).toEqual({
      errors: {
        ends: "The end must be after the start.",
        meeting_link: "Use a full link that starts with https://.",
      },
    });
  });

  it("refuses a result for a round that has not started", () => {
    const result = readRoundForm(
      fields({ round_type: "hr_final", starts: "2027-03-16T10:00", outcome: "passed" }),
      now,
    );
    expect(result).toEqual({
      errors: { outcome: "You can save a result only after the round starts." },
    });
  });

  it("asks for a real time zone for the interviewer", () => {
    const base = { round_type: "hr_final", starts: "2027-03-16T10:00" };
    expect(readRoundForm(fields({ ...base, other_tz: "Mars/Olympus" }), now)).toEqual({
      errors: { other_tz: "Pick a time zone from the list, e.g. America/Chicago." },
    });
    expect(readRoundForm(fields({ ...base, other_tz: "" }), now)).toHaveProperty("errors");
    expect(readRoundForm(fields({ ...base, other_tz: "Asia/Kolkata" }), now)).toHaveProperty(
      "data.other_tz",
      "Asia/Kolkata",
    );
  });
});

describe("outcomeLocked", () => {
  it("locks the result until the start time has passed", () => {
    expect(outcomeLocked("", now)).toBe(true);
    expect(outcomeLocked("2027-03-16T10:00", now)).toBe(true);
    expect(outcomeLocked("2027-03-01T10:00", now)).toBe(false);
  });
});

describe("fieldsOf", () => {
  it("fills the boxes from a saved round, in local time that reads back to the same moment", () => {
    const round = makeRound({ starts_at: "2027-03-16T15:00:00.000Z", ends_at: null });
    const filled = fieldsOf(round);
    expect(new Date(filled.starts).toISOString()).toBe(round.starts_at);
    expect(filled.ends).toBe("");
    expect(filled.round_type).toBe(round.round_type);
    expect(filled.notes).toBe(round.notes);
  });
});
