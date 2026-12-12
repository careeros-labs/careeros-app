import { candidateOptions } from "./action-words";
import {
  detectField,
  normalise,
  type Confidence,
  type DetectContext,
  type FormField,
} from "./detect";
import { profileValue, type ProfileKey, type ProfileSnapshot } from "./profile";

/** One line of the fill plan. A null value means: nothing is typed into this field. */
export type FillStep = {
  field: FormField;
  key: ProfileKey | null;
  value: string | null;
  confidence: Confidence;
  reason: string;
  /** 2-3 answers to pick from when no single one is sure. */
  choices?: string[];
};

const PLACEHOLDER = /^(select|choose|please select)\b|^$/;

/** Whole-option matching only: "No" never matches "Non-citizen", and there is no first-option fallback. */
export function pickOption(
  options: string[],
  answer: string,
): { option: string; exact: boolean } | null {
  const want = normalise(answer);
  const real = options.filter((o) => !PLACEHOLDER.test(normalise(o)));
  const exact = real.find((o) => normalise(o) === want);
  if (exact) return { option: exact, exact: true };
  const near = real.filter((o) => normalise(o).startsWith(`${want} `));
  return near.length === 1 && near[0] ? { option: near[0], exact: false } : null;
}

/** Turns a form's fields into fill steps, in the same order. It never touches the page. */
export function planFill(
  fields: FormField[],
  profile: ProfileSnapshot,
  context: DetectContext = {},
): FillStep[] {
  return fields.map((field) => planField(field, profile, context));
}

function planField(field: FormField, profile: ProfileSnapshot, context: DetectContext): FillStep {
  const found = detectField(field, context);
  if (found.kind === "blocked") return skip(field, null, found.reason);
  if (found.kind === "unknown") return skip(field, null, "Unknown question: you answer it");
  const { key } = found;
  if (field.hasValue)
    return { ...skip(field, key, "Already filled in: left as it is"), confidence: "Check" };
  if (field.type === "file" && key !== "resume")
    return skip(field, key, "Attach this file yourself");
  const value = profileValue(profile, key);
  if (value === null) return skip(field, key, "Not in your profile yet");

  let confidence = found.confidence;
  let answer = value;
  if (field.options?.length) {
    const picked = pickOption(field.options, value);
    if (!picked) {
      const choices = candidateOptions(field.options, value);
      if (choices.length)
        return {
          ...skip(field, key, "Several choices could fit: pick one"),
          confidence: "Check",
          choices,
        };
      return skip(field, key, "No choice matches your profile");
    }
    answer = picked.option;
    if (!picked.exact) confidence = "Check";
  }
  const reason =
    confidence === "Sure" ? "From your profile" : "Best guess from your profile: check it";
  return { field, key, value: answer, confidence, reason };
}

function skip(field: FormField, key: ProfileKey | null, reason: string): FillStep {
  return { field, key, value: null, confidence: "Unknown", reason };
}

/** The user's choice per profile field: fill it, always ask me, or never fill. */
export type FieldSwitch = "fill" | "ask" | "never";
export type FieldSwitches = Partial<Record<ProfileKey, FieldSwitch>>;

const SWITCH_REASONS = { ask: "Always ask me: your setting", never: "Never fill: your setting" };

/**
 * Applies the user's switches. A switch can only take an answer away, never add one, so a field
 * the safety rules blocked (it has no profile key) stays blocked. "Always ask me" keeps the known
 * answer as the one choice to click, so the person decides per field (CO-PROF-07).
 */
export function applySwitches(steps: FillStep[], switches: FieldSwitches): FillStep[] {
  return steps.map((step) => {
    const choice = step.key ? switches[step.key] : undefined;
    if (!choice || choice === "fill") return step;
    const choices = choice === "ask" ? (step.value ? [step.value] : step.choices) : undefined;
    return { ...step, value: null, confidence: "Unknown", reason: SWITCH_REASONS[choice], choices };
  });
}
