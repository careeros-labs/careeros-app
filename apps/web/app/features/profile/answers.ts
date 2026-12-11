import type { AnswerOut, AnswerOutKind } from "@careeros/api-client";

type KeyInfo = { question: string; kind: AnswerOutKind; legal: boolean };

// The keys the API keeps (the same kind and legal flag as the server's table); any other is refused.
export const ANSWER_KEYS: Record<string, KeyInfo> = {
  authorized_to_work: {
    question: "Are you authorized to work in the United States?",
    kind: "yes_no",
    legal: true,
  },
  sponsorship: {
    question: "Will you need visa sponsorship, now or in the future?",
    kind: "yes_no",
    legal: true,
  },
  sponsorship_now: { question: "Do you need visa sponsorship now?", kind: "yes_no", legal: true },
  sponsorship_future: {
    question: "Will you need visa sponsorship in the future?",
    kind: "yes_no",
    legal: true,
  },
  us_citizen: { question: "Are you a US citizen?", kind: "yes_no", legal: true },
  over_18: { question: "Are you 18 or older?", kind: "yes_no", legal: true },
  security_clearance: { question: "Security clearance", kind: "text", legal: true },
  eeo_gender: { question: "Gender (voluntary)", kind: "text", legal: true },
  eeo_race: { question: "Race (voluntary)", kind: "text", legal: true },
  eeo_hispanic: { question: "Hispanic or Latino (voluntary)", kind: "text", legal: true },
  eeo_veteran: { question: "Veteran status (voluntary)", kind: "text", legal: true },
  eeo_protected_veteran: {
    question: "Protected veteran status (voluntary)",
    kind: "text",
    legal: true,
  },
  eeo_disability: { question: "Disability status (voluntary)", kind: "text", legal: true },
  notice_period: { question: "Notice period", kind: "text", legal: false },
  start_date: { question: "When can you start?", kind: "text", legal: false },
  relocate: { question: "Are you willing to relocate?", kind: "yes_no", legal: false },
  salary_expectation: { question: "Salary expectation", kind: "text", legal: false },
  desired_rate: { question: "Desired rate", kind: "text", legal: false },
};
export const YEARS_PREFIX = "years_with_";
const MAX_KEY = 56;

export const ANSWER_NOTES = {
  consent: "Tick this box to store a legal or work-status answer.",
};

/** "C++" -> "c_plus_plus", "C#" -> "c_sharp", "Node.js" -> "node_js", as the API names skills. */
export function skillKey(skill: string): string {
  const spelled = skill.toLowerCase().replaceAll("+", " plus ").replaceAll("#", " sharp ");
  return spelled
    .replace(/[^a-z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .join("_");
}

export function questionOf(key: string): string {
  if (key.startsWith(YEARS_PREFIX))
    return `Years with ${key.slice(YEARS_PREFIX.length).replaceAll("_", " ")}`;
  return ANSWER_KEYS[key]?.question ?? key;
}

export function answerText({ answer }: Pick<AnswerOut, "answer">): string {
  if (typeof answer === "boolean") return answer ? "Yes" : "No";
  return String(answer);
}

export type AnswerDraft = {
  key: string; // a key, "years" for a new skill, or "" before a choice
  skill: string;
  value: string; // "yes" / "no" for yes_no
  consent: boolean;
};

/** The key and its rules for a draft; undefined until a question is chosen. */
export function draftKey(draft: AnswerDraft): { key: string; info: KeyInfo } | undefined {
  if (draft.key === "years") {
    const key = YEARS_PREFIX + skillKey(draft.skill);
    return { key, info: { question: "Years with this skill", kind: "number", legal: false } };
  }
  const info = ANSWER_KEYS[draft.key];
  return info && { key: draft.key, info };
}

/** The value to send, or the errors to show (keyed like the server's: key, skill, answer, consent). */
export function checkAnswer(
  draft: AnswerDraft,
  kind: AnswerOutKind,
  legal: boolean,
): { answer?: boolean | number | string; errors: Record<string, string> } {
  const errors: Record<string, string> = {};
  if (!draft.key) errors.key = "Choose a question.";
  if (draft.key === "years") {
    const skill = skillKey(draft.skill);
    if (!skill) errors.skill = "Type a skill, like Python.";
    else if ((YEARS_PREFIX + skill).length > MAX_KEY) errors.skill = "Use a shorter skill name.";
  }
  if (legal && !draft.consent) errors.consent = ANSWER_NOTES.consent;
  const value = draft.value.trim();
  let answer: boolean | number | string | undefined;
  if (kind === "yes_no") {
    if (value === "yes" || value === "no") answer = value === "yes";
    else errors.answer = "Choose Yes or No.";
  } else if (kind === "number") {
    if (/^\d{1,2}(\.\d{1,2})?$/.test(value) && Number(value) <= 60) answer = Number(value);
    else errors.answer = "Use a number from 0 to 60.";
  } else if (!value) errors.answer = "Type an answer.";
  else if (value.length > 2000) errors.answer = "Use at most 2,000 characters.";
  else answer = value;
  return Object.keys(errors).length > 0 ? { errors } : { answer, errors };
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
const DATED =
  /\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+((?:19|20)\d\d)\b|\b((?:19|20)\d\d)-(\d\d)-\d\d\b/gi;

/** A learned answer (CO-PROF-10) that names a month and year already past; the person re-reads it. */
export function passedDate(answer: AnswerOut["answer"], today = new Date()): string | null {
  const now = today.getFullYear() * 12 + today.getMonth();
  for (const m of String(answer).matchAll(DATED)) {
    const when = m[2]
      ? Number(m[2]) * 12 + MONTHS.indexOf(m[1]!.toLowerCase())
      : Number(m[3]) * 12 + Number(m[4]) - 1;
    if (when < now) return m[0];
  }
  return null;
}
