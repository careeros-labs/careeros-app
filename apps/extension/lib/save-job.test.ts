import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MESSAGES } from "./auth";
import { API, contentScript, EXTENSION_URL, fakeApi, popup, problem } from "./fake-api";
import { saveReply, SAVE_MESSAGES } from "./save-job";

const PAGE = "https://boards.greenhouse.io/examplebank/jobs/4242";
const POSTING = {
  title: "Data Engineer",
  company: "Example Bank",
  location: "Austin, TX",
  employment_type: "CONTRACTOR",
  date_posted: "2026-12-01",
  apply_url: PAGE,
  description: "<p>Build data pipelines.</p>",
};

let server: ReturnType<typeof fakeApi>;
const save = (message: object, sender: object = popup) =>
  saveReply({ type: "save-job", ...message }, sender, EXTENSION_URL, server.auth);
const callsTo = (path: string) => server.api.calls.filter((c) => c.url === `${API}${path}`);

beforeEach(async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  server = fakeApi();
  vi.stubGlobal("fetch", server.fetch);
  await server.ask("sign-in");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("saving the job page to CareerOS", () => {
  it("captures the page as a job, then saves it as an application", async () => {
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({ saved: true });
    const [capture] = callsTo("/api/v1/jobs/capture");
    expect(capture?.method).toBe("POST");
    expect(capture?.headers.get("content-type")).toBe("application/json");
    expect(capture?.headers.get("authorization")).toBe("Bearer access-1");
    expect(capture?.json).toEqual({ url: PAGE, posting: POSTING });
    const [application] = callsTo("/api/v1/applications");
    expect(application?.json).toEqual({ job_id: "job-1" });
    expect(application?.headers.get("authorization")).toBe("Bearer access-1");
  });

  it("is fine when the job and the application are already known", async () => {
    await save({ url: PAGE, posting: POSTING });
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({ saved: true });
  });

  it("uses the token type the server gave", async () => {
    server = fakeApi();
    server.api.tokenType = "DPoP";
    vi.stubGlobal("fetch", server.fetch);
    await server.ask("sign-in");
    await save({ url: PAGE, posting: POSTING });
    expect(callsTo("/api/v1/jobs/capture")[0]?.headers.get("authorization")).toBe("DPoP access-1");
  });

  it("sends only known text fields from the page and drops empty ones", async () => {
    const page = { title: " Data Engineer ", company: "", pay_text: 42, salary: "x", location: [] };
    await save({ url: PAGE, posting: page });
    expect(callsTo("/api/v1/jobs/capture")[0]?.json).toEqual({
      url: PAGE,
      posting: { title: "Data Engineer" },
    });
  });

  it("does not send an address that is not http or https", async () => {
    for (const url of ["javascript:alert(1)", "", 42, undefined]) {
      await expect(save({ url, posting: POSTING })).resolves.toEqual({
        saved: false,
        error: "This page's address can't be saved.",
      });
    }
    expect(callsTo("/api/v1/jobs/capture")).toEqual([]);
  });

  it("explains a 422 url_not_allowed in plain words and saves nothing", async () => {
    server.api.captureAnswers.push(problem(422, "url_not_allowed"));
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({
      saved: false,
      error: SAVE_MESSAGES.badAddress,
    });
    expect(callsTo("/api/v1/applications")).toEqual([]);
  });

  it("explains a page without a title", async () => {
    server.api.captureAnswers.push(problem(422, "validation_failed"));
    await expect(save({ url: PAGE, posting: {} })).resolves.toEqual({
      saved: false,
      error: SAVE_MESSAGES.noTitle,
    });
  });

  it("explains a token that is not allowed to save jobs", async () => {
    server.api.captureAnswers.push(problem(403, "insufficient_scope"));
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({
      saved: false,
      error: SAVE_MESSAGES.notAllowed,
    });
  });

  it("refreshes once on a 401 and then saves", async () => {
    server.api.captureAnswers.push(new Response(null, { status: 401 }));
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({ saved: true });
    expect(server.grants("refresh_token")).toHaveLength(1);
    expect(callsTo("/api/v1/jobs/capture")).toHaveLength(2);
  });

  it("asks to sign in again when the API still says 401 after a refresh", async () => {
    server.api.captureAnswers.push(...[1, 2, 3].map(() => new Response(null, { status: 401 })));
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({
      saved: false,
      error: MESSAGES.ended,
    });
    expect(callsTo("/api/v1/jobs/capture")).toHaveLength(2);
    expect(server.session.size).toBe(0);
  });

  it("asks to sign in first, without calling the API, when signed out", async () => {
    await server.ask("sign-out");
    const before = server.api.calls.length;
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({
      saved: false,
      error: SAVE_MESSAGES.signInFirst,
    });
    expect(server.api.calls).toHaveLength(before);
  });

  it("says so when CareerOS cannot be reached", async () => {
    server.fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(save({ url: PAGE, posting: POSTING })).resolves.toEqual({
      saved: false,
      error: MESSAGES.unreachable,
    });
  });

  it("answers only our own pages, and only save messages", async () => {
    await expect(save({ url: PAGE, posting: POSTING }, contentScript)).resolves.toBe(undefined);
    await expect(saveReply({ type: "sign-in" }, popup, EXTENSION_URL, server.auth)).resolves.toBe(
      undefined,
    );
    expect(callsTo("/api/v1/jobs/capture")).toEqual([]);
  });
});
