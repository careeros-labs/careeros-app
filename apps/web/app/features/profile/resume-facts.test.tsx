import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { PROFILE, makeResume } from "../../mocks/profile";
import { renderScreens, server } from "../../mocks/test-server";
import { ResumesSection } from "./resumes-section";

const FACTS = [
  {
    kind: "title",
    value: "Data Engineer",
    line: 4,
    source: "rules",
    sureness: "sure",
    quote: "Data Engineer | Acme | 2020 - 2023",
  },
  {
    kind: "skill",
    value: "Airflow",
    line: 5,
    source: "local_model",
    sureness: "estimate",
    quote: "- Built Airflow jobs",
  },
  {
    kind: "location",
    value: "Austin, TX",
    line: 2,
    source: "rules",
    sureness: "sure",
    quote: "Austin, TX",
  },
];
const PREFS = { titles: ["Analyst"], places: [], employment_types: [], tax_terms: [], skills: [] };

function setup(profiles = [PROFILE]) {
  const saved: unknown[] = [];
  const skills: unknown[] = [];
  server.use(
    http.get("/api/v1/resumes", () => HttpResponse.json([makeResume()])),
    http.get("/api/v1/resumes/:id/profile-suggestions", () => HttpResponse.json(FACTS)),
    http.get("/api/v1/profiles", () => HttpResponse.json(profiles)),
    http.get("/api/v1/profiles/:id/preferences", () =>
      HttpResponse.json((saved.at(-1) as typeof PREFS | undefined) ?? PREFS),
    ),
    http.put("/api/v1/profiles/:id/preferences", async ({ request }) => {
      const body = await request.json();
      saved.push(body);
      return HttpResponse.json(body);
    }),
    http.post("/api/v1/profiles/default/skills", async ({ request }) => {
      skills.push(await request.json());
      return HttpResponse.json({ skills: ["Airflow"] });
    }),
  );
  renderScreens({ "/me": ResumesSection }, "/me");
  return { saved, skills };
}

describe("Found on your resume", () => {
  it("lists each fact with its line and saves nothing until Add is clicked", async () => {
    const { saved, skills } = setup();
    expect(await screen.findByRole("heading", { name: "Found on your resume" })).toBeTruthy();
    expect(await screen.findByText("Data Engineer")).toBeTruthy();
    expect(screen.getAllByText("From your resume line 4")).toHaveLength(1);
    expect(screen.getByText("From your resume line 5")).toBeTruthy();
    expect(saved).toEqual([]);
    expect(skills).toEqual([]);
  });

  it("adds a title to the saved titles and a skill with addSkill", async () => {
    const { saved, skills } = setup();
    const addTitle = await screen.findByRole("button", { name: "Add title Data Engineer" });
    await waitFor(() => expect((addTitle as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(addTitle);
    expect(await screen.findByText("Added.")).toBeTruthy();
    expect(saved[0]).toMatchObject({ titles: ["Analyst", "Data Engineer"] });
    fireEvent.click(screen.getByRole("button", { name: "Add skill Airflow" }));
    await screen.findAllByText("Added.");
    expect(skills).toEqual([{ skill: "Airflow" }]);
  });

  it("skips a fact without saving it", async () => {
    const { saved, skills } = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Skip title Data Engineer" }));
    expect(screen.queryByText("Data Engineer")).toBeNull();
    expect(saved).toEqual([]);
    expect(skills).toEqual([]);
  });

  it("asks for a profile first when there is none", async () => {
    setup([]);
    expect(await screen.findByText(/Save what you are looking for first/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Add / })).toBeNull();
  });

  it("shows how sure each fact is with its line quote", async () => {
    setup();
    expect(await screen.findByText("Estimate")).toBeTruthy();
    expect(screen.getAllByText("Sure")).toHaveLength(2);
    expect(screen.getByText(/Built Airflow jobs/)).toBeTruthy();
  });

  it("Accept all sure facts saves the sure ones only, and keeps both the title and the place", async () => {
    const { saved, skills } = setup();
    const all = await screen.findByRole("button", { name: "Accept all sure facts" });
    await waitFor(() => expect((all as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(all);
    await screen.findAllByText("Added.");
    await waitFor(() => expect(saved).toHaveLength(2));
    expect(saved[1]).toMatchObject({
      titles: ["Analyst", "Data Engineer"],
      places: ["Austin, TX"],
    });
    expect(skills).toEqual([]);
  });
});
