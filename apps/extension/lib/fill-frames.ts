/*
 * Which frame of a tab gets the profile on a Fill click. Application forms are often embedded in an
 * iframe on a company's own page, so the fill script runs in every ATS frame and tells the worker
 * "ready" (loaded) and "active" (the user clicked or typed in it). The worker keeps only frame ids,
 * per tab, in chrome.storage.session, so the list survives the worker being stopped. No page text
 * and no profile data are stored.
 */
import { atsOf, SITE_NOTES, type Ats } from "@careeros/fill-core";
import { isAtsUrl } from "./ats-hosts";
import { fieldsOf } from "./auth";

/** `ats`: which ATS the frame's address is on, for the question map; null for one without a map. */
export type FrameTarget = { frameId: number; documentId: string; ats: Ats | null };
type FrameEntry = FrameTarget & { activeAt: number };
type Store = {
  get(key: string): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
  remove(key: string): Promise<void>;
};
type FrameSender = {
  id?: string;
  url?: string;
  frameId?: number;
  documentId?: string;
  tab?: { id?: number };
};

export const frameKey = (tabId: number) => `fillFrames:${tabId}`;

// Each update reads, changes and writes a tab's list, so updates for one tab run one at a time;
// otherwise two frames saying "ready" together would each write a list without the other.
const queues = new Map<number, Promise<unknown>>();
function oneAtATime<T>(tabId: number, task: () => Promise<T>): Promise<T> {
  const next = (queues.get(tabId) ?? Promise.resolve()).then(task, task);
  const settled = next.catch(() => undefined);
  queues.set(tabId, settled);
  void settled.then(() => {
    if (queues.get(tabId) === settled) queues.delete(tabId);
  });
  return next;
}

async function framesOf(store: Store, tabId: number): Promise<Record<string, FrameEntry>> {
  const entries: Record<string, FrameEntry> = {};
  for (const [id, raw] of fieldsOf((await store.get(frameKey(tabId)))[frameKey(tabId)])) {
    const entry = fieldsOf(raw);
    const frameId = entry.get("frameId");
    const activeAt = entry.get("activeAt");
    const ats =
      (Object.keys(SITE_NOTES) as Ats[]).find((name) => name === entry.get("ats")) ?? null;
    if (typeof frameId === "number" && typeof activeAt === "number")
      entries[id] = { frameId, documentId: id, ats, activeAt };
  }
  return entries;
}

/** Records an ATS frame that says "ready" or "active". The browser fills in the sender, not the page. */
export async function frameReply(
  message: unknown,
  sender: FrameSender,
  extensionId: string,
  store: Store,
  now = Date.now(),
): Promise<{ ok: true } | undefined> {
  const event = fieldsOf(message).get("event");
  if (fieldsOf(message).get("type") !== "fill-frame" || (event !== "ready" && event !== "active"))
    return undefined;
  const { frameId, documentId } = sender;
  const tabId = sender.tab?.id;
  if (sender.id !== extensionId || !isAtsUrl(sender.url)) return undefined;
  if (typeof tabId !== "number" || typeof frameId !== "number" || !documentId) return undefined;
  return oneAtATime(tabId, async () => {
    const frames = await framesOf(store, tabId);
    const activeAt = event === "active" ? now : (frames[documentId]?.activeAt ?? 0);
    // A frame that loaded a new document keeps its frameId; its old document is gone.
    for (const [id, entry] of Object.entries(frames))
      if (entry.frameId === frameId) delete frames[id];
    frames[documentId] = { frameId, documentId, ats: atsOf(sender.url ?? ""), activeAt };
    await store.set({ [frameKey(tabId)]: frames });
    return { ok: true } as const;
  });
}

/**
 * The one frame to fill: the only live ATS frame, or the one the user clicked into last.
 * "ask" when several are live and none was clicked; null when there is none.
 */
export async function findFrame(
  tabId: number,
  store: Store,
  isAlive: (tabId: number, documentId: string) => Promise<boolean>,
): Promise<FrameTarget | "ask" | null> {
  return oneAtATime(tabId, () => pickFrame(tabId, store, isAlive));
}

async function pickFrame(
  tabId: number,
  store: Store,
  isAlive: (tabId: number, documentId: string) => Promise<boolean>,
): Promise<FrameTarget | "ask" | null> {
  const frames = await framesOf(store, tabId);
  const live: FrameEntry[] = [];
  for (const entry of Object.values(frames)) {
    if (await isAlive(tabId, entry.documentId)) live.push(entry);
  }
  if (live.length < Object.keys(frames).length)
    await store.set({ [frameKey(tabId)]: Object.fromEntries(live.map((e) => [e.documentId, e])) });
  live.sort((a, b) => b.activeAt - a.activeAt);
  const [first, second] = live;
  if (!first) return null;
  if (second && first.activeAt === 0) return "ask";
  return { frameId: first.frameId, documentId: first.documentId, ats: first.ats };
}
