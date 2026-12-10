import type { PreferencesOutput } from "@careeros/api-client";

export type KnownPart = {
  id: "status" | "titles" | "places" | "pay" | "resume";
  label: string;
  known: boolean;
  /** The one step that fills it. */
  step: string;
  /** What it unlocks, in plain words with no invented numbers. */
  unlocks: string;
};

/** What the profile knows. Never a grade: each part is known or it is not. */
export function knownParts(p: PreferencesOutput, resumeCount: number): KnownPart[] {
  return [
    {
      id: "status",
      label: "Work status",
      known: !!p.work_status && !!p.work_status_consent,
      step: "Choose your work status",
      unlocks: "jobs that are not open to you are left out",
    },
    {
      id: "titles",
      label: "Job titles",
      known: !!p.titles?.length,
      step: "Add the job titles you want",
      unlocks: "jobs show how well they fit those titles",
    },
    {
      id: "places",
      label: "Places",
      known: !!p.places?.length,
      step: "Add a place or choose remote",
      unlocks: "jobs far from you are marked",
    },
    {
      id: "pay",
      label: "Pay floor",
      known: !!p.rate_floors?.length,
      step: "Add your pay floor",
      unlocks: "jobs below it are hidden for you",
    },
    {
      id: "resume",
      label: "Resume",
      known: resumeCount > 0,
      step: "Upload your resume",
      unlocks: "we can read your past jobs from it, and you confirm each one",
    },
  ];
}
