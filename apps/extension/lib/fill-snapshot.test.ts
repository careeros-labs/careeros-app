import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MESSAGES } from "./auth";
import {
  API,
  contentScript,
  EXTENSION_URL,
  fakeApi,
  MEERA_SNAPSHOT,
  popup,
  problem,
  silentFrame,
} from "./fake-api";
import {
  confirmReply,
  FILL_MESSAGES,
  fillReply,
  profileFromSnapshot,
  switchesReply,
} from "./fill-snapshot";
import type { FrameTarget } from "./fill-frames";
import { seenByUser } from "./visibility";

const MEERA = {
  firstName: "Meera",
  lastName: "Iyer",
  email: "meera@example.com",
  phone: "+1 555 0142",
  city: "Dallas",
  state: "Texas",
  country: "United States",
  linkedin: "https://www.linkedin.com/in/meera-example",
  yearsOfExperience: 7,
  currentTitle: "Data Engineer",
  currentCompany: "Example Bank",
  payExpectation: "85.00 USD per hour (C2C)",
};

describe("profileFromSnapshot", () => {
  it("maps the API's snapshot to the filler's profile", () => {
    expect(profileFromSnapshot(MEERA_SNAPSHOT)).toEqual(MEERA);
  });

  it("leaves out every unknown value instead of guessing", () => {
    const empty = Object.fromEntries(Object.keys(MEERA_SNAPSHOT).map((key) => [key, null]));
    expect(profileFromSnapshot(empty)).toEqual({});
    expect(profileFromSnapshot(null)).toEqual({});
    expect(
      profileFromSnapshot({ first_name: "", email: 42, years_experience: 2.5, website_url: "x" }),
    ).toEqual({ website: "x" });
  });

  it("never takes fields the snapshot should not have, such as work status", () => {
    const extra = { ...MEERA_SNAPSHOT, work_status: "citizen", ssn: "000-00-0000" };
    expect(JSON.stringify(profileFromSnapshot(extra))).not.toMatch(/citizen|000-00/);
  });
});

describe("filling on the user's click", () => {
  let server: ReturnType<typeof fakeApi>;
  const FRAME: FrameTarget = { frameId: 3, documentId: "doc-a", ats: null };
  const LEVER_FRAME: FrameTarget = { ...FRAME, ats: "lever" };
  const findFrame = vi.fn<(tabId: number) => Promise<typeof FRAME | "ask" | null>>();
  const checkVisible = vi.fn<(tabId: number, frame: unknown) => Promise<boolean>>();
  const sendToFrame =
    vi.fn<(tabId: number, frame: unknown, message: unknown) => Promise<unknown>>();
  const storageSet = vi.fn<(items: object) => Promise<void>>();
  const fill = (message: object = { tabId: 7 }, sender: object = popup, sample?: object) =>
    fillReply({ type: "fill-page", ...message }, sender, EXTENSION_URL, server.auth, {
      findFrame,
      checkVisible,
      sendToFrame,
      ...(sample ? { sample: { profile: sample, label: "Sample data" } } : {}),
    });
  const mapCalls = () =>
    server.api.calls.filter(
      (c) => c.url.startsWith(`${API}/api/v1/fill/question-map`) && !c.url.includes("/switches"),
    );
  const snapshotCalls = () =>
    server.api.calls.filter((c) => c.url === `${API}/api/v1/profiles/default/fill-snapshot`);

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    server = fakeApi();
    vi.stubGlobal("fetch", server.fetch);
    // Any write to Chrome storage would show up here.
    vi.stubGlobal("chrome", {
      storage: { local: { set: storageSet }, session: { set: storageSet } },
    });
    findFrame.mockReset().mockResolvedValue(FRAME);
    checkVisible.mockReset().mockResolvedValue(true);
    sendToFrame.mockReset().mockResolvedValue({ fields: 3 });
    storageSet.mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("co_app_14_sends_the_question_map_keys_for_that_ats_with_the_profile", async () => {
    await server.ask("sign-in");
    findFrame.mockResolvedValue(LEVER_FRAME);
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(mapCalls().map((c) => c.url)).toEqual([`${API}/api/v1/fill/question-map?ats=lever`]);
    // Yours and other people's stay apart (theirs is only "Check"); your own question is never
    // in theirs; a key the filler has no value for, or a bad hash, is left out.
    expect(sendToFrame).toHaveBeenCalledWith(7, LEVER_FRAME, {
      type: "fill-page",
      profile: MEERA,
      questions: [["lever|q_17|0a1b2c3d", "firstName"]],
      shared: [["lever|q_20|33334444", "city"]],
    });
  });

  it("co_app_14_fills_without_the_map_when_it_fails_and_never_asks_without_an_ats", async () => {
    await server.ask("sign-in");
    findFrame.mockResolvedValue(LEVER_FRAME);
    server.api.questionMapAnswers.push(problem(500, "internal"));
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(sendToFrame).toHaveBeenLastCalledWith(7, LEVER_FRAME, {
      type: "fill-page",
      profile: MEERA,
    });
    findFrame.mockResolvedValue(FRAME);
    await fill();
    expect(mapCalls()).toHaveLength(1);
    // Sample data in development builds: no sign-in, so no map either.
    findFrame.mockResolvedValue(LEVER_FRAME);
    await fill({ tabId: 7 }, popup, MEERA);
    expect(mapCalls()).toHaveLength(1);
  });

  const switchCalls = () =>
    server.api.calls.filter((c) => c.url === `${API}/api/v1/fill/question-map/switches`);

  it("co_prof_07_sends_the_person_s_switches_with_the_profile_and_fills_nothing_without_them", async () => {
    await server.ask("sign-in");
    server.api.switches = { phone: "ask", linkedin: "never", password: "never" };
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(switchCalls()).toHaveLength(1);
    expect(sendToFrame).toHaveBeenLastCalledWith(7, FRAME, {
      type: "fill-page",
      profile: MEERA,
      switches: { phone: "ask", linkedin: "never" },
    });
    server.api.switchesAnswers.push(problem(500, "internal"));
    await expect(fill()).resolves.toEqual({
      ok: false,
      error: "Your fill settings could not be read. Please try again.",
    });
    expect(sendToFrame).toHaveBeenCalledTimes(1);
    // Sample data in development builds: no API, so no switches either.
    await fill({ tabId: 7 }, popup, MEERA);
    expect(switchCalls()).toHaveLength(2);
    expect(storageSet).not.toHaveBeenCalled();
  });

  it("co_prof_07_the_popup_reads_and_saves_the_switches_through_the_worker_only_known_ones", async () => {
    const reply = (message: object, sender: object = popup) =>
      switchesReply(message, sender, EXTENSION_URL, server.auth);
    await expect(reply({ type: "fill-switches" })).resolves.toEqual({ ok: false });
    await server.ask("sign-in");
    await expect(reply({ type: "fill-switches" })).resolves.toEqual({ ok: true, switches: {} });
    await expect(
      reply({ type: "fill-switches", switches: { email: "ask", password: "never", city: "x" } }),
    ).resolves.toEqual({ ok: true, switches: { email: "ask" } });
    expect(server.api.switches).toEqual({ email: "ask" });
    await expect(reply({ type: "fill-switches" })).resolves.toEqual({
      ok: true,
      switches: { email: "ask" },
    });
    // Not our page, or another message: no answer at all.
    await expect(
      reply({ type: "fill-switches" }, { id: "x", url: "https://evil.example/" }),
    ).resolves.toBeUndefined();
    await expect(reply({ type: "fill-page" })).resolves.toBeUndefined();
  });

  const pdf = (bytes: Uint8Array, headers: Record<string, string>) =>
    new Response(bytes as BodyInit, { headers });
  const resumeCalls = () =>
    server.api.calls.filter((c) => c.url === `${API}/api/v1/profiles/default/fill-resume`);

  it("co_app_02_sends_the_resume_bytes_with_the_header_name_only_on_the_click", async () => {
    await server.ask("sign-in");
    await server.ask("auth-status");
    expect(resumeCalls()).toEqual([]);
    const bytes = Uint8Array.from([37, 80, 68, 70, 0, 255, 128]);
    server.api.resumeAnswers.push(
      pdf(bytes, {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'attachment; filename="ravi-kumar.pdf"',
      }),
    );
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(resumeCalls()).toHaveLength(1);
    expect(sendToFrame).toHaveBeenCalledWith(7, FRAME, {
      type: "fill-page",
      profile: MEERA,
      resume: { name: "ravi-kumar.pdf", type: "application/pdf", base64: btoa("%PDF\0\xff\x80") },
    });
    expect(storageSet).not.toHaveBeenCalled();
  });

  it("co_app_02_fills_without_a_resume_on_404_sample_mode_and_files_over_10_mb", async () => {
    await server.ask("sign-in");
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(sendToFrame).toHaveBeenLastCalledWith(7, FRAME, { type: "fill-page", profile: MEERA });
    server.api.resumeAnswers.push(new Response("boom", { status: 500 }));
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(sendToFrame).toHaveBeenLastCalledWith(7, FRAME, { type: "fill-page", profile: MEERA });
    server.api.resumeAnswers.push(pdf(new Uint8Array(10 * 1024 * 1024 + 1), {}));
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(sendToFrame).toHaveBeenLastCalledWith(7, FRAME, { type: "fill-page", profile: MEERA });
    const before = resumeCalls().length;
    server.api.resumeAnswers.push(pdf(new Uint8Array(3), {}));
    await fill({ tabId: 7 }, popup, MEERA);
    expect(resumeCalls()).toHaveLength(before);
  });

  it("fetches the snapshot only on the click and sends it to that one tab", async () => {
    await server.ask("sign-in");
    await server.ask("auth-status");
    expect(snapshotCalls()).toEqual([]);
    await expect(fill()).resolves.toEqual({ ok: true });
    expect(snapshotCalls()).toHaveLength(1);
    expect(snapshotCalls()[0]?.headers.get("authorization")).toBe("Bearer access-1");
    expect(sendToFrame).toHaveBeenCalledTimes(1);
    expect(findFrame).toHaveBeenCalledWith(7);
    expect(sendToFrame).toHaveBeenCalledWith(7, FRAME, { type: "fill-page", profile: MEERA });
    // Nothing is kept: the next click asks the API again.
    await fill();
    expect(snapshotCalls()).toHaveLength(2);
  });

  it("never writes profile data to Chrome storage", async () => {
    await server.ask("sign-in");
    await fill();
    expect(storageSet).not.toHaveBeenCalled();
    const stored = JSON.stringify([...server.session.values()]);
    expect(stored).not.toMatch(/Meera|meera@example\.com|555 0142/);
  });

  it("asks to sign in, without calling the API, when signed out", async () => {
    await expect(fill()).resolves.toEqual({ ok: false, error: "Sign in to fill forms" });
    expect(server.api.calls).toEqual([]);
    expect(sendToFrame).not.toHaveBeenCalled();
  });

  it.each([
    [problem(403, "acceptance_required"), "Finish setting up in CareerOS first"],
    [
      problem(404, "not_found"),
      "Add your contact details in CareerOS (Me → Contact) to fill forms",
    ],
    [
      problem(501, "not_built"),
      "Add your contact details in CareerOS (Me → Contact) to fill forms",
    ],
    [problem(500, "internal"), FILL_MESSAGES.failed],
  ])(
    "explains an answer the filler cannot use, and sends nothing to the page",
    async (answer, error) => {
      await server.ask("sign-in");
      server.api.snapshotAnswers.push(answer);
      await expect(fill()).resolves.toEqual({ ok: false, error });
      expect(sendToFrame).not.toHaveBeenCalled();
    },
  );

  it("asks to sign in again when the API still says 401 after a refresh", async () => {
    await server.ask("sign-in");
    server.api.snapshotAnswers.push(
      new Response(null, { status: 401 }),
      new Response(null, { status: 401 }),
    );
    await expect(fill()).resolves.toEqual({ ok: false, error: MESSAGES.ended });
  });

  it("gives the popup the values to copy when the tab has no form we fill", async () => {
    await server.ask("sign-in");
    findFrame.mockResolvedValueOnce(null);
    await expect(fill()).resolves.toEqual({
      ok: false,
      error: FILL_MESSAGES.notAts,
      profile: MEERA,
    });
    sendToFrame.mockRejectedValueOnce(new Error("Receiving end does not exist."));
    await expect(fill()).resolves.toMatchObject({ ok: false, error: FILL_MESSAGES.notAts });
  });

  it("refuses a form its page hides or covers, before reading the profile", async () => {
    await server.ask("sign-in");
    checkVisible.mockResolvedValueOnce(false);
    await expect(fill()).resolves.toEqual({
      ok: false,
      error: "The form on this page is hidden, so CareerOS won't fill it.",
    });
    expect(checkVisible).toHaveBeenCalledWith(7, FRAME);
    expect(snapshotCalls()).toEqual([]);
    expect(sendToFrame).not.toHaveBeenCalled();
  });

  it("treats a frame whose visibility check never answers as hidden, after 2 s", async () => {
    await server.ask("sign-in");
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
    const { win } = silentFrame();
    checkVisible.mockImplementationOnce(() => seenByUser(win, {} as Element));
    const reply = fill();
    await vi.advanceTimersByTimeAsync(2_000);
    await expect(reply).resolves.toEqual({ ok: false, error: FILL_MESSAGES.hidden });
    expect(snapshotCalls()).toEqual([]);
    expect(sendToFrame).not.toHaveBeenCalled();
  });

  it("says so when the frame finds itself hidden as the profile arrives", async () => {
    await server.ask("sign-in");
    sendToFrame.mockResolvedValueOnce({ hidden: true });
    await expect(fill()).resolves.toEqual({ ok: false, error: FILL_MESSAGES.hidden });
  });

  it("asks which form to fill when the page has several, before reading the profile", async () => {
    await server.ask("sign-in");
    findFrame.mockResolvedValueOnce("ask");
    await expect(fill()).resolves.toEqual({
      ok: false,
      error:
        "This page has more than one application form. Click into the one to fill, then click Fill again.",
    });
    expect(snapshotCalls()).toEqual([]);
    expect(sendToFrame).not.toHaveBeenCalled();
  });

  it("uses the built-in sample in development builds, with its label, through the same path", async () => {
    await expect(fill({ tabId: 7 }, popup, { firstName: "Ravi" })).resolves.toEqual({ ok: true });
    expect(server.api.calls).toEqual([]);
    expect(sendToFrame).toHaveBeenCalledWith(7, FRAME, {
      type: "fill-page",
      profile: { firstName: "Ravi" },
      label: "Sample data",
    });
  });

  it("answers only our own pages, and only fill messages with a tab", async () => {
    await server.ask("sign-in");
    await expect(fill({ tabId: 7 }, contentScript)).resolves.toBe(undefined);
    await expect(fill({ tabId: "7" })).resolves.toBe(undefined);
    await expect(
      fillReply({ type: "save-job" }, popup, EXTENSION_URL, server.auth, {
        findFrame,
        checkVisible,
        sendToFrame,
      }),
    ).resolves.toBe(undefined);
    expect(snapshotCalls()).toEqual([]);
  });
});

describe("remembering a question on the user's click (CO-APP-14)", () => {
  let server: ReturnType<typeof fakeApi>;
  const LEVER_PAGE = { ...contentScript, url: "https://jobs.lever.co/examplebank/1234/apply" };
  const CONFIRM = {
    type: "fill-confirm",
    field_path: "q_17",
    question_hash: "0a1b2c3d",
    answer_key: "firstName",
  };
  const confirm = (message: object = CONFIRM, sender: object = LEVER_PAGE) =>
    confirmReply(message, sender, contentScript.id, server.auth);
  const puts = () => server.api.calls.filter((c) => c.method === "PUT");

  beforeEach(() => {
    server = fakeApi();
    vi.stubGlobal("fetch", server.fetch);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("co_app_14_saves_the_key_with_the_ats_from_the_browser_s_address", async () => {
    await server.ask("sign-in");
    // The page's frame cannot choose the ATS: the browser-given address decides.
    await expect(confirm({ ...CONFIRM, ats: "workday" })).resolves.toEqual({ ok: true });
    expect(puts().map((c) => [c.url, c.json])).toEqual([
      [
        `${API}/api/v1/fill/question-map`,
        { ats: "lever", field_path: "q_17", question_hash: "0a1b2c3d", answer_key: "firstName" },
      ],
    ]);
  });

  it("co_app_14_a_dpop_sign_in_proves_the_put_itself", async () => {
    server.api.tokenType = "DPoP";
    await server.ask("sign-in");
    // The fake server checks the proof's method: a proof made for POST would be refused (401).
    await expect(confirm()).resolves.toEqual({ ok: true });
    expect(puts()[0]?.headers.get("authorization")).toMatch(/^DPoP /);
  });

  it("co_app_14_never_sends_an_answer_or_a_message_from_anywhere_else", async () => {
    await server.ask("sign-in");
    const refused: [object, object][] = [
      [{ ...CONFIRM, answer_key: "Meera Iyer" }, LEVER_PAGE],
      [{ ...CONFIRM, answer_key: "notice_period" }, LEVER_PAGE],
      [{ ...CONFIRM, question_hash: "meera" }, LEVER_PAGE],
      [{ ...CONFIRM, field_path: "x".repeat(201) }, LEVER_PAGE],
      [CONFIRM, popup],
      [CONFIRM, { ...LEVER_PAGE, id: "other" }],
      [CONFIRM, { ...LEVER_PAGE, url: "https://careers.example.com/apply" }],
      // An ATS with no question map yet.
      [CONFIRM, { ...LEVER_PAGE, url: "https://jobs.ashbyhq.com/acme/1/application" }],
    ];
    for (const [message, sender] of refused)
      await expect(confirm(message, sender)).resolves.toBe(undefined);
    expect(puts()).toEqual([]);
  });

  it("co_app_14_says_not_saved_when_signed_out_or_the_api_fails", async () => {
    await expect(confirm()).resolves.toEqual({ ok: false });
    expect(puts()).toEqual([]);
    await server.ask("sign-in");
    server.api.confirmAnswers.push(problem(422, "validation_failed"));
    await expect(confirm()).resolves.toEqual({ ok: false });
  });
});
