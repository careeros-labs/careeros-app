import type { LinkedInCheckOut } from "@careeros/api-client";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { renderScreens, server } from "../../mocks/test-server";
import { LinkedInCheck } from "./linkedin-check";

const NOTE = "Rules only, no AI: dated job lines are compared by employer.";

function answer(body: Partial<LinkedInCheckOut>) {
  const sent: unknown[] = [];
  server.use(
    http.post("/api/v1/linkedin-check", async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json({
        mismatches: [],
        linkedin_roles: 2,
        resume_roles: 2,
        note: NOTE,
        ...body,
      });
    }),
  );
  return sent;
}

function paste(text: string) {
  renderScreens({ "/": LinkedInCheck }, "/");
  fireEvent.change(screen.getByLabelText("Your LinkedIn About and Experience text"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: "Check" }));
}

describe("LinkedIn check", () => {
  it("sends the pasted text once and lists the differences", async () => {
    const sent = answer({
      mismatches: ["LinkedIn lists Example Health; your resume does not name it."],
    });
    paste("Example Health\nAnalyst\nMar 2017 - May 2018");
    const list = await screen.findByRole("list", { name: "Differences" });
    expect(list.textContent).toContain("Example Health");
    expect(sent).toEqual([{ text: "Example Health\nAnalyst\nMar 2017 - May 2018" }]);
    expect(screen.getByText(NOTE)).toBeTruthy();
  });

  it("says so when nothing differs", async () => {
    answer({});
    paste("Example Bank\nData Engineer\n2021 - Present");
    expect(
      await screen.findByText("No differences found between LinkedIn and your resume."),
    ).toBeTruthy();
  });

  it("says when no jobs could be read, or there is no resume yet", async () => {
    answer({ linkedin_roles: 0 });
    paste("just some words");
    expect(await screen.findByText(/No jobs with dates could be read from that text/)).toBeTruthy();
  });

  it("asks for a resume first when none is uploaded", async () => {
    answer({ resume_roles: 0 });
    paste("Example Bank\nData Engineer\n2021 - Present");
    expect(
      await screen.findByText(/Upload a resume with an Experience section first/),
    ).toBeTruthy();
  });

  it("does not send an empty box", async () => {
    const sent = answer({});
    paste("   ");
    expect(await screen.findByText("Paste your LinkedIn text first.")).toBeTruthy();
    await waitFor(() => expect(sent).toEqual([]));
  });
});
