/*
 * Filling a form with the user's real CareerOS profile. On the user's Fill click only, the worker
 * reads GET /api/v1/profiles/default/fill-snapshot, sends the values in one message to the one tab
 * the user is looking at, and keeps nothing: no cache, no Chrome storage.
 */
import {
  atsOf,
  isProfileKey,
  type Ats,
  type ProfileKey,
  type ProfileSnapshot,
  type FieldSwitches,
} from "@careeros/fill-core";
import { isAtsUrl } from "./ats-hosts";
import { fieldsOf, isOwnPage, MESSAGES, SignInError, type Auth, type Sender } from "./auth";
import { parseSwitches } from "./fill-settings";
import type { FrameTarget } from "./fill-frames";

export const FILL_MESSAGES = {
  signIn: "Sign in to fill forms",
  acceptance: "Finish setting up in CareerOS first",
  contact: "Add your contact details in CareerOS (Me → Contact) to fill forms",
  notAts:
    "Open a job application on Greenhouse, Lever, Ashby, Workable or Workday, then try again. Or copy your answers and paste them yourself:",
  failed: "Your profile could not be loaded. Please try again.",
  hidden: "The form on this page is hidden, so CareerOS won't fill it.",
  switches: "Your fill settings could not be read. Please try again.",
  chooseForm:
    "This page has more than one application form. Click into the one to fill, then click Fill again.",
};

// The snapshot's text fields and the filler's names for them.
type TextKey = Exclude<keyof ProfileSnapshot, "yearsOfExperience">;
const TEXT_FIELDS: [string, TextKey][] = [
  ["first_name", "firstName"],
  ["last_name", "lastName"],
  ["email", "email"],
  ["phone", "phone"],
  ["city", "city"],
  ["state", "state"],
  ["country", "country"],
  ["linkedin_url", "linkedin"],
  ["github_url", "github"],
  ["website_url", "website"],
  ["current_title", "currentTitle"],
  ["current_company", "currentCompany"],
];

const text = (value: unknown) => (typeof value === "string" && value.trim() ? value : undefined);

/** "85.00 USD per hour (C2C)", or nothing when any part is missing. */
function payExpectation(raw: unknown): string | undefined {
  const rate = fieldsOf(raw);
  const amount = rate.get("amount");
  const parts = [
    typeof amount === "number" ? String(amount) : text(amount),
    text(rate.get("currency")),
    text(rate.get("period")),
    text(rate.get("tax_term")),
  ];
  if (parts.some((part) => part === undefined)) return undefined;
  const [value, currency, period, term] = parts;
  return `${value} ${currency} per ${period} (${term?.toUpperCase()})`;
}

/** The API's snapshot as the filler's profile: null or anything unexpected becomes absent. */
export function profileFromSnapshot(raw: unknown): ProfileSnapshot {
  const fields = fieldsOf(raw);
  const profile: ProfileSnapshot = {};
  for (const [from, to] of TEXT_FIELDS) {
    const value = text(fields.get(from));
    if (value !== undefined) profile[to] = value;
  }
  const years = fields.get("years_experience");
  if (typeof years === "number" && Number.isInteger(years) && years >= 0)
    profile.yearsOfExperience = years;
  const pay = payExpectation(fields.get("rate_expectation"));
  if (pay) profile.payExpectation = pay;
  return profile;
}

/** [questionKey, profile key] pairs of the question map (CO-APP-14): keys only, never answers. */
export type Questions = [string, ProfileKey][];

/** The map's rows this filler can use, yours and other people's apart; a question you confirmed is yours. */
export function questionsFromMap(raw: unknown, ats: Ats): { yours: Questions; shared: Questions } {
  const yours = new Map<string, ProfileKey>();
  const shared = new Map<string, ProfileKey>();
  const items = fieldsOf(raw).get("items");
  for (const item of Array.isArray(items) ? items : []) {
    const row = fieldsOf(item);
    const [path, hash, key, source] = ["field_path", "question_hash", "answer_key", "source"].map(
      (k) => row.get(k),
    );
    if (typeof path !== "string" || typeof hash !== "string" || !/^[0-9a-f]{8}$/.test(hash))
      continue;
    // Answer-bank keys (notice_period) have no value in the fill snapshot, so they are left out.
    if (typeof key !== "string" || !isProfileKey(key)) continue;
    const id = `${ats}|${path}|${hash}`;
    if (source === "you") yours.set(id, key);
    else if (source === "people") shared.set(id, key);
  }
  for (const id of yours.keys()) shared.delete(id);
  return { yours: [...yours], shared: [...shared] };
}

/** The resume file for this click only; Chrome messages carry JSON, so the bytes are base64. */
export type ResumeFile = { name: string; type: string; base64: string };
const MAX_RESUME_BYTES = 10 * 1024 * 1024;

/** What the content script receives: the profile, once, for this click. */
export type FillMessage = {
  type: "fill-page";
  profile: ProfileSnapshot;
  resume?: ResumeFile;
  label?: string;
  /** Your own confirmations ("Sure") and other people's ("Check"). */
  questions?: Questions;
  shared?: Questions;
  /** Your fill / ask / never choice per field (CO-PROF-07), from the API. */
  switches?: FieldSwitches;
};
export type FillReply = { ok: boolean; error?: string; profile?: ProfileSnapshot };
export type FillDeps = {
  /** The one ATS frame of the tab to fill; "ask" when the user must pick; null when none. */
  findFrame(tabId: number): Promise<FrameTarget | "ask" | null>;
  /** Asks the frame whether the user can see it (an embedding page may hide or cover it). */
  checkVisible(tabId: number, frame: FrameTarget): Promise<boolean>;
  sendToFrame(tabId: number, frame: FrameTarget, message: FillMessage): Promise<unknown>;
  /** Development builds only: a made-up profile instead of the API's answer. */
  sample?: { profile: ProfileSnapshot; label: string };
};

async function loadProfile(auth: Auth): Promise<ProfileSnapshot | string> {
  if (!(await auth.isSignedIn())) return FILL_MESSAGES.signIn;
  const response = await auth.apiFetch("/api/v1/profiles/default/fill-snapshot");
  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return profileFromSnapshot(body);
  const code = fieldsOf(fieldsOf(body).get("error")).get("code");
  if (code === "acceptance_required") return FILL_MESSAGES.acceptance;
  if (response.status === 404 || response.status === 501) return FILL_MESSAGES.contact;
  return FILL_MESSAGES.failed;
}

async function loadQuestions(
  auth: Auth,
  ats: Ats,
): Promise<{ yours: Questions; shared: Questions }> {
  try {
    const response = await auth.apiFetch(`/api/v1/fill/question-map?ats=${ats}`);
    if (response.ok) return questionsFromMap(await response.json(), ats);
  } catch {
    // The map only helps: without it the form still fills from the rules.
  }
  return { yours: [], shared: [] };
}

const SWITCHES_URL = "/api/v1/fill/question-map/switches";

/** The person's switches, or null when the API did not answer: then nothing is filled. */
async function loadSwitches(auth: Auth): Promise<FieldSwitches | null> {
  try {
    const response = await auth.apiFetch(SWITCHES_URL);
    if (!response.ok) return null;
    return parseSwitches(fieldsOf(await response.json()).get("switches"));
  } catch {
    return null;
  }
}

/** The person's newest resume, or nothing: a missing, failed or too big file never stops the fill. */
async function loadResume(auth: Auth): Promise<ResumeFile | undefined> {
  try {
    const response = await auth.apiFetch("/api/v1/profiles/default/fill-resume");
    if (!response.ok) return undefined;
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes.length === 0 || bytes.length > MAX_RESUME_BYTES) return undefined;
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000)
      binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const name = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
    return {
      name: name ?? "resume.pdf",
      type: response.headers.get("Content-Type") ?? "application/pdf",
      base64: btoa(binary),
    };
  } catch {
    return undefined;
  }
}

/** Answers a "fill-page" click from our own pages; anything else gets no answer. */
export async function fillReply(
  message: unknown,
  sender: Sender,
  extensionUrl: string,
  auth: Auth,
  deps: FillDeps,
): Promise<FillReply | undefined> {
  const fields = fieldsOf(message);
  const tabId = fields.get("tabId");
  if (!isOwnPage(sender, extensionUrl) || fields.get("type") !== "fill-page") return undefined;
  if (typeof tabId !== "number" || !Number.isInteger(tabId)) return undefined;
  const frame = await deps.findFrame(tabId);
  if (frame === "ask") return { ok: false, error: FILL_MESSAGES.chooseForm };
  // Before the profile is even read: a hidden form gets nothing.
  if (frame && !(await deps.checkVisible(tabId, frame)))
    return { ok: false, error: FILL_MESSAGES.hidden };
  let profile: ProfileSnapshot | string;
  try {
    profile = deps.sample ? deps.sample.profile : await loadProfile(auth);
  } catch (error) {
    return { ok: false, error: error instanceof SignInError ? error.message : MESSAGES.retry };
  }
  if (typeof profile === "string") return { ok: false, error: profile };
  const label = deps.sample?.label;
  // No fill script in this tab: the popup (our own page) shows the values to copy instead.
  if (!frame) return { ok: false, error: FILL_MESSAGES.notAts, profile };
  const { yours, shared } =
    frame.ats && !deps.sample ? await loadQuestions(auth, frame.ats) : { yours: [], shared: [] };
  // A "never fill" the person set must hold, so without the switches nothing is filled.
  const switches = deps.sample ? {} : await loadSwitches(auth);
  if (!switches) return { ok: false, error: FILL_MESSAGES.switches };
  const resume = deps.sample ? undefined : await loadResume(auth);
  try {
    const answer = await deps.sendToFrame(tabId, frame, {
      type: "fill-page",
      profile,
      ...(resume ? { resume } : {}),
      ...(label ? { label } : {}),
      ...(yours.length ? { questions: yours } : {}),
      ...(shared.length ? { shared } : {}),
      ...(Object.keys(switches).length ? { switches } : {}),
    });
    // The frame checks again as the profile arrives, and drops it when it is hidden.
    if (fieldsOf(answer).get("hidden") === true) return { ok: false, error: FILL_MESSAGES.hidden };
    return { ok: true };
  } catch {
    return { ok: false, error: FILL_MESSAGES.notAts, profile };
  }
}

/**
 * "This question is my First name": saved on the user's click in the panel (CO-APP-14). Only our own
 * script in an ATS frame may ask; the ATS comes from the browser-given address, and only a key is
 * sent, never an answer.
 */
/**
 * Answers "fill-switches" from our own pages (the popup's Fill settings): with `switches`, saves
 * them on the API; without, reads them. Only known fields and choices ever reach the API.
 */
export async function switchesReply(
  message: unknown,
  sender: Sender,
  extensionUrl: string,
  auth: Auth,
): Promise<{ ok: boolean; switches?: FieldSwitches } | undefined> {
  const fields = fieldsOf(message);
  if (!isOwnPage(sender, extensionUrl) || fields.get("type") !== "fill-switches") return undefined;
  try {
    if (!(await auth.isSignedIn())) return { ok: false };
    if (!fields.has("switches")) {
      const switches = await loadSwitches(auth);
      return switches ? { ok: true, switches } : { ok: false };
    }
    const switches = parseSwitches(fields.get("switches"));
    return { ok: (await auth.apiFetch(SWITCHES_URL, { switches }, "PUT")).ok, switches };
  } catch {
    return { ok: false };
  }
}

export async function confirmReply(
  message: unknown,
  sender: { id?: string; url?: string },
  extensionId: string,
  auth: Auth,
): Promise<{ ok: boolean } | undefined> {
  const fields = fieldsOf(message);
  if (fields.get("type") !== "fill-confirm") return undefined;
  const ats = sender.id === extensionId && isAtsUrl(sender.url) ? atsOf(sender.url ?? "") : null;
  const [path, hash, key] = ["field_path", "question_hash", "answer_key"].map((k) => fields.get(k));
  if (!ats || typeof path !== "string" || path.length > 200) return undefined;
  if (typeof hash !== "string" || !/^[0-9a-f]{8}$/.test(hash)) return undefined;
  if (typeof key !== "string" || !isProfileKey(key)) return undefined;
  try {
    if (!(await auth.isSignedIn())) return { ok: false };
    const body = { ats, field_path: path, question_hash: hash, answer_key: key };
    return { ok: (await auth.apiFetch("/api/v1/fill/question-map", body, "PUT")).ok };
  } catch {
    return { ok: false };
  }
}
