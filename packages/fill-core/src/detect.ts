import type { ProfileKey } from "./profile";
import { SITE_NOTES, type Ats } from "./site-notes";

/** One question on a form, described without the DOM. */
export type FormField = {
  /** Input type, or "select", "textarea", "radio" (one entry per radio group). */
  type: string;
  label?: string;
  ariaLabel?: string;
  nearbyText?: string;
  placeholder?: string;
  name?: string;
  id?: string;
  autocomplete?: string;
  options?: string[];
  hasValue?: boolean;
};

export type Confidence = "Sure" | "Check" | "Unknown";

export type Detection =
  | { kind: "profile"; key: ProfileKey; confidence: "Sure" | "Check" }
  | { kind: "blocked"; reason: string }
  | { kind: "unknown" };

const NEVER_TYPES = new Set(["password", "hidden", "submit", "button", "reset", "image"]);
// Secrets, ID documents and money details: the extension never types these, whoever asks.
const NEVER_TEXT =
  /password|passcode|one time|\botp\b|verification code|security code|captcha|card number|credit card|debit card|\bcvv\b|\bcvc\b|card expir|passport|driv(er|ing)( s)? licen[cs]e|\bi 9\b|social security|\bssn\b|bank account|routing number|account number|\biban\b/;
const NEVER_AUTOCOMPLETE = /password|one-time-code|\bcc-/;
// Legal, work-status, EEO and other personal questions: only the user answers these.
const ASK_ME =
  /sponsor|\bvisa\b|authori[sz]|entitled to work|eligib|right to work|legally|citizen|immigration|permanent resident|green card|clearance|gender|\bsex\b|\brace\b|ethnic|hispanic|latin[oax]|veteran|disab|orientation|pronoun|transgender|religio|marital|birth|\bdob\b|criminal|convict|felony|(current|previous|prior|last) (salary|compensation|pay)|salary history|sanction|cuba|\biran\b|north korea|syria|crimea|export control|certify|attest|acknowledge|i agree|consent|ever (worked|been employed)|relative|signature/;
const SOMEONE_ELSE = /referr|reference|emergency|manager|recruiter|supervisor/;

type Rule = {
  key: ProfileKey;
  text: RegExp;
  autocomplete?: string[];
  /** An input type that by itself says what the field is. */
  inputType?: string;
  fileOnly?: true;
  /** The profile answer may not fit every wording, so the user checks it. */
  guess?: true;
};

// Adapted from Job Hunter extension/fill.js: the label patterns. Earlier rules win.
const RULES: Rule[] = [
  { key: "email", text: /e ?mail/, autocomplete: ["email"], inputType: "email" },
  {
    key: "phone",
    text: /phone|mobile|\bcell\b/,
    autocomplete: ["tel", "tel-national"],
    inputType: "tel",
  },
  { key: "firstName", text: /first ?name|given ?name|\bfname\b/, autocomplete: ["given-name"] },
  {
    key: "lastName",
    text: /last ?name|surname|family ?name|\blname\b/,
    autocomplete: ["family-name"],
  },
  { key: "fullName", text: /^(full |legal |your |candidate )?name$/, autocomplete: ["name"] },
  { key: "linkedin", text: /linked ?in/ },
  { key: "github", text: /git ?hub/ },
  { key: "website", text: /website|portfolio|personal (site|page|url)/, autocomplete: ["url"] },
  { key: "city", text: /\bcity\b/, autocomplete: ["address-level2"] },
  {
    key: "state",
    text: /^(state|province|state province|state or province)$|which state|state of residence/,
    autocomplete: ["address-level1"],
  },
  { key: "country", text: /^country$|country of residence/, autocomplete: ["country-name"] },
  { key: "yearsOfExperience", text: /years of (\w+ )?experience|how many years/, guess: true },
  {
    key: "currentTitle",
    text: /(current|present|most recent) (job )?(title|role|position)/,
    autocomplete: ["organization-title"],
  },
  {
    key: "currentCompany",
    text: /(current|present|most recent) (company|employer)/,
    autocomplete: ["organization"],
  },
  {
    key: "payExpectation",
    text: /(expected|desired) (salary|pay|rate|compensation)|(salary|pay|rate|compensation) (expectation|requirement)|hourly rate/,
    guess: true,
  },
  { key: "coverLetter", text: /cover letter/ },
  { key: "resume", text: /resume|résumé|\bcv\b/, fileOnly: true },
];

/** Lower case, camelCase and punctuation turned into single spaces: "first_Name *" -> "first name". */
export function normalise(text: string): string {
  return text
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

/**
 * What the page is: its ATS, the questions this person confirmed there, and the ones 10+ other
 * people confirmed (`shared`: only "Check", since "Sure" is for the person's own data).
 */
export type DetectContext = { ats?: Ats | null; confirmed?: QuestionMap; shared?: QuestionMap };

/**
 * The shared map (CO-APP-14): (ats, field path, hash of the question's words) → an answer key,
 * saved once a person confirms it. It holds keys only, never an answer.
 */
export type QuestionMap = ReadonlyMap<string, ProfileKey>;

// FNV-1a, 32 bits: the same few lines give the same hash on the server.
function fnv1a(text: string): string {
  let hash = 0x811c9dc5;
  for (const byte of new TextEncoder().encode(text)) {
    hash ^= byte;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

/** The field's name (or id), and a hash of its normalised words: what the API stores. */
export function questionParts(field: FormField) {
  const words = normalise(
    [field.label, field.ariaLabel, field.nearbyText].filter(Boolean).join(" "),
  );
  return { fieldPath: field.name ?? field.id ?? "", questionHash: fnv1a(words) };
}

/** "lever|q_17|9f3a…": the ATS, the field's name (or id), and a hash of its normalised words. */
export function questionKey(ats: Ats, field: FormField): string {
  const { fieldPath, questionHash } = questionParts(field);
  return `${ats}|${fieldPath}|${questionHash}`;
}

/**
 * The ladder: safety blocks first, always; then a question this person confirmed; then the ATS
 * template; then autocomplete; then rules on the label, then on name, id and placeholder; and
 * last other people's mapping (Check).
 */
export function detectField(field: FormField, context: DetectContext = {}): Detection {
  const seen = [field.label, field.ariaLabel, field.nearbyText];
  const hidden = [field.name, field.id, field.placeholder];
  const all = normalise([...seen, ...hidden].filter(Boolean).join(" "));
  const tokens = (field.autocomplete ?? "").toLowerCase().split(/\s+/);

  if (
    NEVER_TYPES.has(field.type) ||
    NEVER_TEXT.test(all) ||
    NEVER_AUTOCOMPLETE.test(tokens.join(" "))
  )
    return {
      kind: "blocked",
      reason: "Never filled: passwords, codes, CAPTCHA, ID numbers, bank or card details, buttons",
    };
  if (ASK_ME.test(all))
    return { kind: "blocked", reason: "Always ask me: a legal or personal question" };
  // Boxes often mean "I agree" or "I certify", so the user always ticks them.
  if (field.type === "checkbox") return { kind: "blocked", reason: "Always ask me: tick boxes" };
  if (SOMEONE_ELSE.test(all)) return { kind: "unknown" };

  const question = context.ats ? questionKey(context.ats, field) : null;
  if (context.ats && question) {
    const mapped = context.confirmed?.get(question);
    if (mapped) return { kind: "profile", key: mapped, confidence: "Sure" };
    const name = field.name ?? "";
    const template = SITE_NOTES[context.ats].fields.find((f) => f.name.test(name));
    if (template) return { kind: "profile", key: template.key, confidence: "Sure" };
  }

  const found = (rule: Rule): Detection => ({
    kind: "profile",
    key: rule.key,
    confidence: rule.guess ? "Check" : "Sure",
  });
  const usable = RULES.filter((rule) => !rule.fileOnly || field.type === "file");
  for (const rule of usable) {
    if (rule.autocomplete?.some((t) => tokens.includes(t)) || rule.inputType === field.type)
      return found(rule);
  }
  for (const text of seen) {
    const rule = text && usable.find((r) => r.text.test(normalise(text)));
    if (rule) return found(rule);
  }
  for (const text of hidden) {
    const rule = text && usable.find((r) => r.text.test(normalise(text)));
    if (rule) return { kind: "profile", key: rule.key, confidence: "Check" };
  }
  // Last: other people's mapping, only when the page itself gives no answer.
  const shared = question ? context.shared?.get(question) : undefined;
  if (shared) return { kind: "profile", key: shared, confidence: "Check" };
  return { kind: "unknown" };
}
