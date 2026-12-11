import { useSyncExternalStore } from "react";

// CO-EVAL-06: "Learn later" and "Not for me" on a gap row. A plan is per skill, not per job, so the
// same gap carries the answer on every posting. Remembered per device like the theme.
// shortcut: device-only until the API has JobPriority.plan and PUT /me/skill-plans/{skill}; move there then.
export type SkillPlan = "learn_later" | "not_for_me";
const KEY = "careeros.skill-plans";
const listeners = new Set<() => void>();
let remembered: Record<string, SkillPlan> = {};

function read(): Record<string, SkillPlan> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}") as Record<string, SkillPlan>;
  } catch {
    return remembered;
  }
}

export function setSkillPlan(skill: string, plan: SkillPlan | null) {
  const plans = { ...read() };
  if (plan) plans[skill] = plan;
  else delete plans[skill];
  remembered = plans;
  try {
    localStorage.setItem(KEY, JSON.stringify(plans));
  } catch {
    // Not remembered after this visit.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useSkillPlan(skill: string): SkillPlan | null {
  return useSyncExternalStore(
    subscribe,
    () => read()[skill] ?? null,
    () => null,
  );
}
