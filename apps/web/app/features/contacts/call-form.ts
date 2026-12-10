import { type CallIn, PromiseInWhoOwes } from "@careeros/api-client";

export type PromiseFields = { who_owes: string; text: string; due_on: string };
/** What the boxes hold. `when` is datetime-local text in the user's own zone. */
export type CallFields = {
  when: string;
  application_ids: string[];
  notes: string;
  told_rate: string;
  told_availability: string;
  rtr_given: "" | "yes" | "no";
  promises: PromiseFields[];
};
export type CallErrors = Partial<Record<"when" | "promises", string>>;

export const WHO_OWES_LABELS: Record<PromiseInWhoOwes, string> = { me: "Me", them: "Them" };
export const BLANK_PROMISE: PromiseFields = { who_owes: "them", text: "", due_on: "" };

/** "2027-03-16T10:00" for now in this browser's zone, the format of <input type="datetime-local">. */
export function nowInput(now: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}T${two(now.getHours())}:${two(now.getMinutes())}`;
}

export function blankCall(now: Date): CallFields {
  return {
    when: nowInput(now),
    application_ids: [],
    notes: "",
    told_rate: "",
    told_availability: "",
    rtr_given: "",
    promises: [],
  };
}

/** The body to send, or what to fix. A promise row left empty is dropped, not an error. */
export function readCallForm(fields: CallFields): { data: CallIn } | { errors: CallErrors } {
  const errors: CallErrors = {};
  // A datetime-local value has no offset, so the browser reads it as the user's own time.
  const when = new Date(fields.when);
  if (!fields.when || Number.isNaN(when.getTime())) errors.when = "Pick when the call was.";
  const promises = fields.promises.filter((p) => p.text.trim() || p.due_on);
  if (promises.some((p) => !p.text.trim())) errors.promises = "Write what was promised.";
  if (Object.keys(errors).length > 0) return { errors };
  const text = (value: string) => value.trim() || null;
  return {
    data: {
      called_at: when.toISOString(),
      application_ids: fields.application_ids,
      notes: text(fields.notes),
      told_rate: text(fields.told_rate),
      told_availability: text(fields.told_availability),
      rtr_given: fields.rtr_given === "" ? null : fields.rtr_given === "yes",
      promises: promises.map((p) => ({
        who_owes: p.who_owes === "me" ? "me" : "them",
        text: p.text.trim(),
        due_on: p.due_on || null,
      })),
    },
  };
}
