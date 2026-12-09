/*
 * Saving the job page the user is on: the worker sends what the page's JSON-LD said to
 * POST /api/v1/jobs/capture, then saves the job with POST /api/v1/applications. Runs only when
 * the user clicks "Save this job" in the popup.
 */
import { safeHttpUrl } from "@careeros/fill-core";
import { fieldsOf, isOwnPage, MESSAGES, SignInError, type Auth, type Sender } from "./auth";

// The posting fields the capture endpoint accepts; it refuses any other name.
const POSTING_FIELDS = [
  "title",
  "company",
  "location",
  "employment_type",
  "pay_text",
  "date_posted",
  "apply_url",
  "description",
];

export const SAVE_MESSAGES = {
  badAddress: "This page's address can't be saved.",
  noTitle: "This page doesn't give the job's title, so it can't be saved.",
  notAllowed: "Sign out, sign in again and allow saving jobs, then try again.",
  signInFirst: "Sign in to save jobs to CareerOS.",
  failed: "Saving did not work. Please try again.",
};

export type SaveReply = { saved: boolean; error?: string };

/** Page text is untrusted: only known field names with non-empty text are kept. */
function postingFrom(raw: unknown): Record<string, string> {
  const fields = fieldsOf(raw);
  const posting: Record<string, string> = {};
  for (const name of POSTING_FIELDS) {
    const value = fields.get(name);
    if (typeof value === "string" && value.trim()) posting[name] = value.trim();
  }
  return posting;
}

async function explain(response: Response): Promise<string> {
  const code = fieldsOf(fieldsOf(await response.json().catch(() => null)).get("error")).get("code");
  if (code === "url_not_allowed") return SAVE_MESSAGES.badAddress;
  if (response.status === 422) return SAVE_MESSAGES.noTitle;
  if (response.status === 403) return SAVE_MESSAGES.notAllowed;
  return SAVE_MESSAGES.failed;
}

async function saveJob(auth: Auth, url: string, posting: Record<string, string>) {
  if (!(await auth.isSignedIn())) return { saved: false, error: SAVE_MESSAGES.signInFirst };
  const captured = await auth.apiFetch("/api/v1/jobs/capture", { url, posting });
  if (!captured.ok) return { saved: false, error: await explain(captured) };
  const jobId = fieldsOf(await captured.json().catch(() => null)).get("id");
  if (typeof jobId !== "string") return { saved: false, error: SAVE_MESSAGES.failed };
  const saved = await auth.apiFetch("/api/v1/applications", { job_id: jobId });
  return saved.ok ? { saved: true } : { saved: false, error: await explain(saved) };
}

/** Answers a "save-job" message from our own pages; anything else gets no answer. */
export async function saveReply(
  message: unknown,
  sender: Sender,
  extensionUrl: string,
  auth: Auth,
): Promise<SaveReply | undefined> {
  const fields = fieldsOf(message);
  if (!isOwnPage(sender, extensionUrl) || fields.get("type") !== "save-job") return undefined;
  const url = safeHttpUrl(fields.get("url"));
  if (!url) return { saved: false, error: SAVE_MESSAGES.badAddress };
  try {
    return await saveJob(auth, url, postingFrom(fields.get("posting")));
  } catch (error) {
    return {
      saved: false,
      error: error instanceof SignInError ? error.message : MESSAGES.retry,
    };
  }
}
