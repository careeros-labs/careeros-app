import { beforeEach, describe, expect, it, vi } from "vitest";
import { isAtsUrl } from "./ats-hosts";
import { findFrame, frameReply } from "./fill-frames";

const EXTENSION_ID = "careeros-test-id";
const EMBED = "https://job-boards.greenhouse.io/embed/job_app?for=examplebank&token=4242";
const LEVER = "https://jobs.lever.co/examplebank/1234/apply";

let stored: Map<string, unknown>;
const store = {
  get: async (key: string) => (stored.has(key) ? { [key]: stored.get(key) } : {}),
  set: async (items: Record<string, unknown>) => {
    for (const [key, value] of Object.entries(items)) stored.set(key, value);
  },
  remove: async (key: string) => void stored.delete(key),
};
const frame = (frameId: number, documentId: string, url = EMBED, tabId = 7) => ({
  id: EXTENSION_ID,
  url,
  frameId,
  documentId,
  tab: { id: tabId },
});
const say = (event: string, sender: object, now = 1_000) =>
  frameReply({ type: "fill-frame", event }, sender, EXTENSION_ID, store, now);

beforeEach(() => {
  stored = new Map();
});

describe("isAtsUrl", () => {
  it("is true only on the ATS applicant hosts, embedded forms included", () => {
    expect(isAtsUrl(EMBED)).toBe(true);
    expect(isAtsUrl(LEVER)).toBe(true);
    expect(isAtsUrl("https://careers.example.com/jobs/4242")).toBe(false);
    expect(isAtsUrl("https://app.greenhouse.io/people")).toBe(false);
    expect(isAtsUrl("not a url")).toBe(false);
    expect(isAtsUrl(undefined)).toBe(false);
  });
});

describe("frameReply: ATS frames say where they are", () => {
  it("records a ready frame of a tab, without any page data", async () => {
    await expect(say("ready", frame(3, "doc-a"))).resolves.toEqual({ ok: true });
    expect(stored.get("fillFrames:7")).toEqual({
      "doc-a": { frameId: 3, documentId: "doc-a", ats: "greenhouse", activeAt: 0 },
    });
  });

  it("remembers when the user last clicked into a frame", async () => {
    await say("ready", frame(3, "doc-a"));
    await say("active", frame(3, "doc-a"), 5_000);
    await say("ready", frame(3, "doc-a"), 6_000);
    expect(stored.get("fillFrames:7")).toEqual({
      "doc-a": { frameId: 3, documentId: "doc-a", ats: "greenhouse", activeAt: 5_000 },
    });
  });

  it("records every frame when several say ready at the same time", async () => {
    await Promise.all([
      say("ready", frame(3, "doc-a")),
      say("ready", frame(5, "doc-b", LEVER)),
      say("active", frame(6, "doc-c"), 2_000),
    ]);
    expect(Object.keys(stored.get("fillFrames:7") ?? {}).sort()).toEqual([
      "doc-a",
      "doc-b",
      "doc-c",
    ]);
  });

  it("forgets the frame's earlier document when it loads a new one", async () => {
    await say("ready", frame(3, "doc-a"));
    await say("ready", frame(3, "doc-b"));
    expect(Object.keys(stored.get("fillFrames:7") ?? {})).toEqual(["doc-b"]);
  });

  it("ignores frames that are not on an ATS host, other extensions and our own pages", async () => {
    const senders = [
      frame(0, "doc-c", "https://careers.example.com/jobs/4242"),
      { ...frame(3, "doc-a"), id: "other" },
      { id: EXTENSION_ID, url: "chrome-extension://careeros-test-id/popup.html" },
      { ...frame(3, "doc-a"), documentId: undefined },
    ];
    for (const sender of senders) await expect(say("ready", sender)).resolves.toBe(undefined);
    await expect(say("submit", frame(3, "doc-a"))).resolves.toBe(undefined);
    expect(stored.size).toBe(0);
  });
});

describe("findFrame: exactly one frame per Fill click", () => {
  const alive = vi.fn<(tabId: number, documentId: string) => Promise<boolean>>();
  beforeEach(() => alive.mockReset().mockResolvedValue(true));

  const GREENHOUSE_A = { frameId: 3, documentId: "doc-a", ats: "greenhouse" };

  it("co_app_14_remembers_each_frame_s_ats_from_the_browser_s_address", async () => {
    await say("active", frame(5, "doc-b", LEVER), 2_000);
    await expect(findFrame(7, store, alive)).resolves.toEqual({
      frameId: 5,
      documentId: "doc-b",
      ats: "lever",
    });
    // An ATS with no question map yet (Ashby) still fills; it just has no ATS name.
    await say("active", frame(6, "doc-c", "https://jobs.ashbyhq.com/acme/1/application"), 3_000);
    await expect(findFrame(7, store, alive)).resolves.toMatchObject({
      documentId: "doc-c",
      ats: null,
    });
  });

  it("finds no frame in a tab that has none", async () => {
    await expect(findFrame(7, store, alive)).resolves.toBe(null);
  });

  it("takes the only ATS frame, clicked into or not", async () => {
    await say("ready", frame(3, "doc-a"));
    await expect(findFrame(7, store, alive)).resolves.toEqual(GREENHOUSE_A);
  });

  it("takes the frame the user clicked into last when there are several", async () => {
    await say("ready", frame(3, "doc-a"));
    await say("ready", frame(5, "doc-b", LEVER));
    await say("active", frame(5, "doc-b", LEVER), 2_000);
    await say("active", frame(3, "doc-a"), 3_000);
    await expect(findFrame(7, store, alive)).resolves.toEqual(GREENHOUSE_A);
  });

  it("asks when there are several and the user clicked into none", async () => {
    await say("ready", frame(3, "doc-a"));
    await say("ready", frame(5, "doc-b", LEVER));
    await expect(findFrame(7, store, alive)).resolves.toBe("ask");
  });

  it("skips and forgets documents that are gone, and never mixes tabs", async () => {
    await say("ready", frame(3, "doc-a"));
    await say("active", frame(5, "doc-b", LEVER), 9_000);
    await say("ready", frame(4, "doc-other-tab", EMBED, 8));
    alive.mockImplementation(async (_tab, documentId) => documentId !== "doc-b");
    await expect(findFrame(7, store, alive)).resolves.toEqual(GREENHOUSE_A);
    expect(Object.keys(stored.get("fillFrames:7") ?? {})).toEqual(["doc-a"]);
    expect(alive).not.toHaveBeenCalledWith(7, "doc-other-tab");
  });
});
