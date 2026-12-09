import type { JobDetail } from "@careeros/api-client";
import { screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { applicationPage, makeApplication } from "../mocks/applications";
import { makeJob, searchPage } from "../mocks/jobs";
import { makeRound } from "../mocks/rounds";
import { PREFERENCES, PROFILE } from "../mocks/profile";
import { renderScreens, server } from "../mocks/test-server";
import Today from "./today";

const fit = (score: number, label: "excellent" | "good" | "fair" | "low") => ({
  score,
  label,
  reasons: [],
});

function job(n: number, overrides: Partial<JobDetail>) {
  return makeJob({
    id: `0193b0a0-0000-7000-8000-00000000b00${n}`,
    title: `Job ${n}`,
    ...overrides,
  });
}

/** The API answers; each part can be swapped. Returns the query strings asked. */
function api({
  profiles = [PROFILE],
  jobs = [] as JobDetail[],
  applications = [] as ReturnType<typeof makeApplication>[],
  searchStatus = 200,
  applicationsStatus = 200,
} = {}) {
  const asked: Record<string, URLSearchParams> = {};
  server.use(
    http.get("/api/v1/profiles", () => HttpResponse.json(profiles)),
    http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () => HttpResponse.json(PREFERENCES)),
    http.get("/api/v1/jobs/search", ({ request }) => {
      asked.search = new URL(request.url).searchParams;
      return searchStatus === 200
        ? HttpResponse.json(searchPage(jobs))
        : HttpResponse.json({ error: { code: "x", message: "" } }, { status: searchStatus });
    }),
    http.get("/api/v1/applications", ({ request }) => {
      asked.applications = new URL(request.url).searchParams;
      return applicationsStatus === 200
        ? HttpResponse.json(applicationPage(applications))
        : HttpResponse.json({ error: { code: "x", message: "" } }, { status: applicationsStatus });
    }),
  );
  return asked;
}

function open() {
  return renderScreens({ "/": Today }, "/");
}

describe("Today", () => {
  it("asks a new user to finish setting up and explains why jobs have no fit yet", async () => {
    api({ profiles: [], jobs: [job(1, { fit: null })] });
    open();

    const setup = await screen.findByRole("region", { name: "Finish setting up" });
    expect(within(setup).getByRole("link").getAttribute("href")).toBe("/me");
    expect(
      await screen.findByRole("link", { name: "Set your preferences to see how well jobs fit" }),
    ).toBeTruthy();
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("still asks to finish setting up when only the work status is saved", async () => {
    api();
    const onlyWorkStatus = {
      titles: [],
      places: [],
      workplace: null,
      employment_types: [],
      tax_terms: [],
      rate_floors: [],
      skills: [],
      work_status: "green_card",
      work_status_consent: true,
    };
    server.use(
      http.get(`/api/v1/profiles/${PROFILE.id}/preferences`, () =>
        HttpResponse.json(onlyWorkStatus),
      ),
    );
    open();

    expect(await screen.findByRole("region", { name: "Finish setting up" })).toBeTruthy();
  });

  it("shows the top 5 new jobs that fit well, best first, each with Save", async () => {
    const asked = api({
      jobs: [
        job(1, { fit: fit(72, "good") }),
        job(2, { fit: fit(40, "low") }),
        job(3, { fit: fit(91, "excellent") }),
        job(4, { fit: fit(60, "fair") }),
        job(5, { fit: fit(80, "good") }),
        job(6, { fit: fit(75, "good") }),
        job(7, { fit: fit(88, "excellent") }),
        job(8, { fit: fit(71, "good") }),
      ],
    });
    open();

    const block = await screen.findByRole("region", { name: "New jobs that fit you" });
    const list = await within(block).findByRole("list", { name: "New jobs" });
    const titles = [...list.children].map((li) => li.querySelector("bdi")?.textContent);
    expect(titles).toEqual(["Job 3", "Job 7", "Job 5", "Job 6", "Job 1"]);
    expect(within(block).getAllByRole("button", { name: /^Save Job/ })).toHaveLength(5);
    expect(asked.search?.get("posted_within")).toBe("3");
  });

  it("lists applications waiting on the user with the next step in plain words", async () => {
    const asked = api({
      applications: [
        makeApplication(),
        makeApplication({
          id: "0193b0a0-0000-7000-8000-0000000000f3",
          stage: "interview",
          job: {
            id: "0193b0a0-0000-7000-8000-00000000a003",
            title: "ML Engineer",
            company_name: "Acme Analytics",
            workplace: "remote",
          },
        }),
      ],
    });
    open();

    const block = await screen.findByRole("region", { name: "Applications waiting on you" });
    expect(await within(block).findByText("Apply next")).toBeTruthy();
    expect(within(block).getByText("Get ready for the interview")).toBeTruthy();
    expect(asked.applications?.getAll("stage")).toEqual([
      "saved",
      "interview",
      "offer",
      "negotiating",
    ]);
  });

  it("says Done for today when nothing is left", async () => {
    api({ jobs: [job(1, { fit: fit(30, "low") })] });
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
  });

  it("keeps the other blocks when one of them fails", async () => {
    api({ searchStatus: 500, applications: [makeApplication()] });
    open();

    const jobs = await screen.findByRole("region", { name: "New jobs that fit you" });
    expect(await within(jobs).findByText("New jobs could not be loaded.")).toBeTruthy();
    expect(within(jobs).getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(await screen.findByText("Apply next")).toBeTruthy();
    expect(screen.queryByText("You're done for today.")).toBeNull();
  });

  it("says plainly when the account has no access, in each block", async () => {
    api({ searchStatus: 403, applicationsStatus: 403 });
    open();

    const jobs = await screen.findByRole("region", { name: "New jobs that fit you" });
    expect(await within(jobs).findByText("You don't have access to this.")).toBeTruthy();
    const waiting = screen.getByRole("region", { name: "Applications waiting on you" });
    expect(await within(waiting).findByText("You don't have access to this.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("does not search jobs when Jobs is not turned on for the account", async () => {
    const asked = api({ jobs: [job(1, { fit: fit(90, "excellent") })] });
    server.use(
      http.get("/api/v1/me", () =>
        HttpResponse.json({
          id: "0193b0a0-0000-7000-8000-000000000001",
          email: "ravi@example.com",
          name: "Ravi",
          role: "member",
          workspace_id: "0193b0a0-0000-7000-8000-000000000002",
          flags: { jobs: false, tracker: true, profile: true },
        }),
      ),
    );
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "New jobs that fit you" })).toBeNull();
    expect(asked.search).toBeUndefined();
  });

  it("does not list applications when Applications is not turned on for the account", async () => {
    const asked = api({
      jobs: [job(1, { fit: fit(30, "low") })],
      applications: [makeApplication()],
    });
    server.use(
      http.get("/api/v1/me", () =>
        HttpResponse.json({
          id: "0193b0a0-0000-7000-8000-000000000001",
          email: "ravi@example.com",
          name: "Ravi",
          role: "member",
          workspace_id: "0193b0a0-0000-7000-8000-000000000002",
          flags: { jobs: true, tracker: false, profile: true },
        }),
      ),
    );
    open();

    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Applications waiting on you" })).toBeNull();
    expect(asked.applications).toBeUndefined();
  });

  it("shows the next interview with its time, type and meeting link", async () => {
    api();
    const asked: URLSearchParams[] = [];
    const round = makeRound({ starts_at: "2027-03-16T15:00:00Z" });
    server.use(
      http.get("/api/v1/interviews", ({ request }) => {
        asked.push(new URL(request.url).searchParams);
        return HttpResponse.json({ items: [{ ...round, job: makeApplication().job }] });
      }),
    );
    open();

    const block = await screen.findByRole("region", { name: "Next interview" });
    expect(within(block).getByText("Client technical · Video · Pending")).toBeTruthy();
    expect(within(block).getByRole("link", { name: "Senior Data Engineer" })).toBeTruthy();
    expect(within(block).getByRole("link", { name: "Join the meeting" }).getAttribute("href")).toBe(
      "https://meet.example.com/abc",
    );
    expect(block.querySelector("time")?.getAttribute("datetime")).toBe(round.starts_at);
    expect(asked[0]?.get("upcoming")).toBe("true");
    expect(asked[0]?.get("limit")).toBe("1");
  });

  it("hides Next interview when none is coming up", async () => {
    api({ jobs: [job(1, { fit: fit(30, "low") })] });
    open();
    expect(await screen.findByText("You're done for today.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Next interview" })).toBeNull();
  });
});
