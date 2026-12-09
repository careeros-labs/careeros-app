import { describe, expect, it } from "vitest";

import { makeRound } from "../../mocks/rounds";
import { icsHref, roundIcs } from "./ics";

const job = {
  id: "0193b0a0-0000-7000-8000-00000000a001",
  title: "Senior Data Engineer",
  company_name: "Acme, Analytics",
  workplace: "remote" as const,
};
const now = new Date("2027-03-10T12:00:00Z");

describe("roundIcs", () => {
  it("writes one event in UTC with the link and no private notes", () => {
    const round = makeRound({
      starts_at: "2027-03-16T15:00:00Z",
      ends_at: "2027-03-16T16:00:00Z",
      with_whom: "Lina",
      location: null,
      meeting_link: "https://meet.example.com/abc",
      notes: "Ask about the C2C rate",
    });

    expect(roundIcs(round, job, now).split("\r\n")).toEqual([
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//CareerOS//Interviews//EN",
      "BEGIN:VEVENT",
      `UID:${round.id}@careeros`,
      "DTSTAMP:20270310T120000Z",
      "DTSTART:20270316T150000Z",
      "DTEND:20270316T160000Z",
      "SUMMARY:Client technical: Senior Data Engineer at Acme\\, Analytics",
      "URL:https://meet.example.com/abc",
      "DESCRIPTION:With: Lina\\nFormat: Video\\nJoin: https://meet.example.com/abc",
      "END:VEVENT",
      "END:VCALENDAR",
      "",
    ]);
  });

  it("counts a round without an end as one hour, keeps the place and drops an unsafe link", () => {
    const round = makeRound({
      starts_at: "2027-03-16T15:00:00Z",
      ends_at: null,
      format: "onsite",
      with_whom: null,
      location: "Example Bank; floor 3",
      meeting_link: "javascript:alert(1)",
    });

    const lines = roundIcs(round, job, now).split("\r\n");
    expect(lines).toContain("DTEND:20270316T160000Z");
    expect(lines).toContain("LOCATION:Example Bank\\; floor 3");
    expect(lines).toContain("DESCRIPTION:Format: On-site");
    expect(lines.some((line) => line.startsWith("URL:"))).toBe(false);
  });

  it("keeps line breaks and control characters in outside text from starting new calendar lines", () => {
    const round = makeRound({
      starts_at: "2027-03-16T15:00:00Z",
      ends_at: "2027-03-16T16:00:00Z",
      format: null,
      with_whom: "Lina\r\nATTENDEE:mailto:x@example.com",
      location: "Room 4\nBEGIN:VALARM",
      meeting_link: null,
    });
    const odd = {
      ...job,
      title: "Data Engineer\rATTACH:https://evil.example/x\rURL:https://evil.example\rEND:VEVENT",
      company_name: "Acme\u0007\u001b Analytics",
    };

    const text = roundIcs(round, odd, now);
    // Calendar apps may break a line at a lone \r or \n too, so count every kind of break.
    const unfolded = text.replace(/\r\n /g, "");
    const names = unfolded
      .split(/\r\n|\r|\n/)
      .filter(Boolean)
      .map((line) => line.split(":")[0]);
    expect(names).toEqual([
      "BEGIN",
      "VERSION",
      "PRODID",
      "BEGIN",
      "UID",
      "DTSTAMP",
      "DTSTART",
      "DTEND",
      "SUMMARY",
      "LOCATION",
      "DESCRIPTION",
      "END",
      "END",
    ]);
    expect(text.replace(/\r\n/g, "")).not.toMatch(/\p{Cc}/u);
    expect(unfolded).toContain(
      "SUMMARY:Client technical: Data Engineer\\nATTACH:https://evil.example/x\\nURL:",
    );
    expect(unfolded).toContain("at Acme Analytics");
    expect(unfolded).toContain("LOCATION:Room 4\\nBEGIN:VALARM");
    expect(unfolded).toContain("DESCRIPTION:With: Lina\\nATTENDEE:mailto:x@example.com");
  });

  it("folds lines longer than 75 characters", () => {
    const round = makeRound({ with_whom: "Meera ".repeat(30).trim() });
    const lines = roundIcs(round, job, now).split("\r\n");
    expect(lines.every((line) => line.length <= 75)).toBe(true);
    expect(lines.some((line) => line.startsWith(" "))).toBe(true);
  });
});

describe("icsHref", () => {
  it("is a calendar data link holding the file text", () => {
    const round = makeRound();
    const href = icsHref(round, job, now);
    expect(href.startsWith("data:text/calendar;charset=utf-8,")).toBe(true);
    expect(decodeURIComponent(href.split(",").slice(1).join(","))).toBe(roundIcs(round, job, now));
  });
});
