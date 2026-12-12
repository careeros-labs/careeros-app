import { describe, expect, it } from "vitest";
import { ravi } from "./fixtures/profile";
import { applySwitches, planFill, PROFILE_LABELS, type FormField } from "./index";

const fields: FormField[] = [
  { type: "text", label: "First name" },
  { type: "email", label: "Email" },
  { type: "text", label: "Phone" },
  { type: "password", label: "Password" },
  { type: "text", label: "Are you legally authorized to work in the US?" },
];

describe("field switches (CO-PROF-07)", () => {
  it("leaves the plan as it is when every switch says fill", () => {
    const plan = planFill(fields, ravi);
    expect(applySwitches(plan, {})).toEqual(plan);
    expect(applySwitches(plan, { email: "fill", phone: "fill" })).toEqual(plan);
  });

  it("turns 'always ask me' and 'never fill' into empty steps with the user's reason", () => {
    const [first, email, phone] = applySwitches(planFill(fields, ravi), {
      email: "ask",
      phone: "never",
    });
    expect(first).toMatchObject({ value: "Ravi", confidence: "Sure" });
    expect(email).toMatchObject({
      key: "email",
      value: null,
      confidence: "Unknown",
      reason: "Always ask me: your setting",
    });
    expect(phone).toMatchObject({ key: "phone", value: null, reason: "Never fill: your setting" });
    expect(phone?.choices).toBeUndefined();
  });

  it("co_prof_07_always_ask_keeps_the_answer_as_one_choice_to_click", () => {
    const [, email] = applySwitches(planFill(fields, ravi), { email: "ask" });
    expect(email).toMatchObject({ value: null, confidence: "Unknown", choices: [ravi.email] });
  });

  it("can never make a blocked field fillable", () => {
    const plan = planFill(fields, ravi);
    const switched = applySwitches(plan, { email: "fill", firstName: "fill", fullName: "fill" });
    expect(switched[3]).toEqual(plan[3]);
    expect(switched[4]).toEqual(plan[4]);
    expect(switched[3]?.value).toBeNull();
    expect(switched[4]?.value).toBeNull();
  });

  it("has a label for every profile field", () => {
    expect(PROFILE_LABELS.email).toBe("Email");
    expect(Object.values(PROFILE_LABELS).every((label) => label.length > 0)).toBe(true);
  });
});
