import {
  type OnboardingInDoneItem,
  type PreferencesOutput,
  getCreateApplicationMutationKey,
  getPassJobMutationKey,
  useGetOnboarding,
  usePutStatusDate,
  useUpdateOnboarding,
} from "@careeros/api-client";
import { useMutationState } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { useDefaultProfile } from "../../lib/default-profile";
import {
  forgetWelcomeAnswers,
  readWelcomeAnswers,
  rememberWelcomeAnswers,
} from "../../lib/welcome-memory";
import {
  CONTRACT_JOB_TYPES,
  JobTypesField,
  PlacesField,
  RateFloorsField,
  STUDENT_JOB_TYPES,
  SkillsField,
  TaxTermsField,
  TitlesField,
  WorkplaceField,
} from "./preference-fields";
import { OnboardingChoices } from "./onboarding-choices";
import { OnboardingPreset } from "./onboarding-preset";
import { type Draft, EMPTY_PREFERENCES, TERMS, checkDraft, toDraft } from "./preferences";
import { ResumesSection } from "./resumes-section";
import { useSavePreferences } from "./use-save-preferences";
import { DATE_FOR, NO_DATE, type PermitDate, WorkStatusStep } from "./work-status-step";

const STEPS = 7;
// CO-UX-02: the API's name for each step, 1 to 7, so a person can stop and come back.
const STEP_KEYS: OnboardingInDoneItem[] = [
  "path",
  "work_status",
  "titles",
  "places",
  "jobs_and_pay",
  "skills",
  "matches",
];
const DATE_NOTE = "Date not saved: tick the box to save it, or clear the date.";
type Path = "contractor" | "student";
const CONTRACT_STARTS: Draft["employment_types"] = ["contract", "contract_to_hire"];
const TAX_STARTS: Draft["tax_terms"] = ["c2c", "w2"];

const QUESTIONS: Record<number, string> = {
  1: "Which kind of job are you looking for?",
  2: "Your work status",
  3: "Which job titles fit you?",
  4: "Where do you want to work?",
  5: "Which jobs and pay will you take?",
  6: "What are your skills?",
  7: "Your first matches",
};

// Seconds per step, from the book's 5-minute setup (careeros-architecture research/notes/strategy/
// autopilot.md Q3, its timings marked as a guess); step 1 is one tap. Shown only as estimates.
const STEP_SECONDS: Record<number, number> = { 1: 15, 2: 60, 3: 45, 4: 30, 5: 45, 6: 45, 7: 30 };
const minutes = (n: number) => (n === 1 ? "1 minute" : `${n} minutes`);

function estimate(step: number): string {
  const here = STEP_SECONDS[step] ?? 0;
  const left = Object.entries(STEP_SECONDS)
    .filter(([s]) => Number(s) >= step)
    .reduce((sum, [, seconds]) => sum + seconds, 0);
  const now = here < 60 ? `${here} seconds` : minutes(Math.round(here / 60));
  const rest = minutes(Math.max(1, Math.round(left / 60)));
  return `About ${now} for this step · about ${rest} ${step === 1 ? "in all" : "left"} (an estimate)`;
}

type Answers = { draft: Draft; path: Path | null; started?: number };
const LISTS = ["titles", "places", "employment_types", "tax_terms", "skills"] as const;

/** The answers this tab kept, or null when there are none or they are not in the expected shape. */
function keptAnswers(): Answers | null {
  const value = readWelcomeAnswers();
  if (typeof value !== "object" || value === null || !("draft" in value)) return null;
  const {
    draft,
    path = null,
    started,
  } = value as {
    draft: unknown;
    path?: unknown;
    started?: unknown;
  };
  if (typeof draft !== "object" || draft === null) return null;
  const fields = draft as Record<string, unknown>;
  const rates = fields.rates as Record<string, unknown> | undefined;
  const ok =
    LISTS.every((name) => Array.isArray(fields[name])) &&
    typeof rates === "object" &&
    TERMS.every((term) => typeof rates?.[term] === "object") &&
    (path === null || path === "contractor" || path === "student") &&
    (started === undefined || typeof started === "number");
  // Checked just above, field by field.
  return ok ? ({ draft, path, started } as Answers) : null;
}

/** When a job was first saved or passed after the setup opened (its one real action), or null. */
function useFirstActionAt(): number | null {
  const [openedAt] = useState(Date.now);
  const select = (m: { state: { submittedAt: number } }) => m.state.submittedAt;
  const saves = useMutationState({
    filters: { mutationKey: getCreateApplicationMutationKey(), status: "success" },
    select,
  });
  const passes = useMutationState({
    filters: { mutationKey: getPassJobMutationKey(), status: "success" },
    select,
  });
  const times = [...saves, ...passes].filter((t) => t >= openedAt);
  return times.length ? Math.min(...times) : null;
}

function readStep(value: string | null): number {
  const step = Number(value);
  return Number.isInteger(step) && step >= 1 && step <= STEPS ? step : 1;
}

type StepsProps = {
  profileId: string | undefined;
  initial: PreferencesOutput;
  matches: ReactNode;
};

function Steps({ profileId, initial, matches }: StepsProps) {
  const [url, setUrl] = useSearchParams();
  const step = readStep(url.get("step"));
  const [kept] = useState(keptAnswers);
  const [draft, setDraft] = useState(() => kept?.draft ?? toDraft(initial));
  const [path, setPath] = useState<Path | null>(kept?.path ?? null);
  // When this tab started the setup; unknown (no "Done in") when kept answers do not say.
  const [started] = useState<number | null>(() => (kept ? (kept.started ?? null) : Date.now()));
  const [skippedAt, setSkippedAt] = useState<number | null>(null);
  const finishedAt = useFirstActionAt() ?? skippedAt;
  const doneIn =
    started !== null && finishedAt !== null ? Math.round((finishedAt - started) / 60_000) : null;
  const [savedDraft, setSavedDraft] = useState<Draft | null>(null);
  // What was saved before this setup: an Undo puts it back (the query refetches after a save).
  const [before] = useState(() => toDraft(initial));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const { save, saving } = useSavePreferences(profileId);
  const [date, setDate] = useState<PermitDate>(NO_DATE);
  const putDate = usePutStatusDate();
  const heading = useRef<HTMLHeadingElement>(null);
  const progress = useUpdateOnboarding();
  const markDone = (done: number) => {
    const key = STEP_KEYS[done - 1];
    if (key) progress.mutate({ data: { done: [key] } });
  };
  // The last step is done with its one real action or Skip (once).
  const finishedOnce = useRef(false);
  useEffect(() => {
    if (finishedAt === null || finishedOnce.current) return;
    finishedOnce.current = true;
    progress.mutate({ data: { done: ["matches"] } });
  }, [finishedAt, progress]);
  // Opened without a step: go on at the first step not done yet; a step in the address wins.
  const saved = useGetOnboarding();
  const resumed = useRef(false);
  useEffect(() => {
    if (resumed.current || !saved.data) return;
    resumed.current = true;
    if (url.has("step")) return;
    const done = saved.data.steps_done;
    const first = STEP_KEYS.findIndex((key) => !done.includes(key));
    // Answers before the Save step live only in the tab that typed them: without them (a new tab),
    // only a finished Save counts, so nothing unsaved is skipped.
    const known = kept !== null || done.includes("skills");
    const resume = !known ? 1 : first === -1 ? STEPS : first + 1;
    if (resume > 1) setUrl({ step: String(resume) }, { replace: true });
  }, [saved.data, url, setUrl, kept]);
  const fields = {
    draft,
    errors,
    onChange: (changed: Partial<Draft>) => {
      const next = { ...draft, ...changed };
      setDraft(next);
      rememberWelcomeAnswers({ draft: next, path, started: started ?? undefined });
    },
  };

  function goTo(next: number) {
    if (next > step) markDone(step);
    setErrors({});
    setMessage("");
    // A new history entry per step, so the browser's Back button also steps back.
    setUrl({ step: String(next) });
    // Each step is a new screen for a screen reader: start reading at its question.
    requestAnimationFrame(() => heading.current?.focus());
  }

  async function finish() {
    const result = await save(draft);
    const dated = draft.work_status ? DATE_FOR[draft.work_status] : undefined;
    // The date waits for the profile save, so the status it belongs to is stored first.
    if (result.ok && dated && date.endsOn && date.consent) {
      try {
        await putDate.mutateAsync({
          kind: dated[0],
          data: { ends_on: date.endsOn, consent: true },
        });
      } catch {
        setMessage("Your answers are saved, but the date is not. Press the button to try again.");
        return;
      }
    }
    if (result.ok) {
      forgetWelcomeAnswers();
      setSavedDraft(draft);
      goTo(7);
    } else {
      setErrors(result.errors);
      setMessage(result.message);
    }
  }

  // Steps 2 and 5 hold answers that can be wrong: check them before going on.
  function nextChecked() {
    const found = checkDraft(draft);
    const asked = step === 2 && draft.work_status && DATE_FOR[draft.work_status];
    if (asked && date.endsOn && !date.consent) found.date_consent = DATE_NOTE;
    if (Object.keys(found).length > 0) setErrors(found);
    else goTo(step + 1);
  }

  const student = path === "student";
  return (
    <div className="flex flex-col gap-6">
      <p className="text-small font-medium text-muted">
        Step {step} of {STEPS}
      </p>
      {step < STEPS && <p className="text-small text-muted">{estimate(step)}</p>}
      <h1 ref={heading} tabIndex={-1} className="text-h1 font-semibold">
        {QUESTIONS[step]}
      </h1>

      {step === 1 && (
        <div className="flex flex-col gap-3">
          {(
            [
              ["contractor", "I look for contracts (C2C, W2, 1099)"],
              ["student", "I am a student or new grad"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={path === value}
              onClick={() => {
                setPath(value);
                // Contracts first (owner, 10 Dec): tick the usual contract terms, never over an answer.
                const same = (a?: string[], b?: string[]) => a?.join() === b?.join();
                const ticked =
                  same(draft.employment_types, CONTRACT_STARTS) &&
                  same(draft.tax_terms, TAX_STARTS);
                // Our own starting ticks go away when the person switches to student; their answers stay.
                const next =
                  value === "contractor" &&
                  !draft.employment_types?.length &&
                  !draft.tax_terms?.length
                    ? { ...draft, employment_types: CONTRACT_STARTS, tax_terms: TAX_STARTS }
                    : value === "student" && ticked
                      ? { ...draft, employment_types: [], tax_terms: [] }
                      : draft;
                setDraft(next);
                rememberWelcomeAnswers({ draft: next, path: value, started: started ?? undefined });
                goTo(2);
              }}
              className={`min-h-14 rounded-card border px-5 text-left text-body-l font-medium ${
                path === value ? "border-primary bg-primary-soft" : "border-line-strong bg-surface"
              }`}
            >
              {label}
            </button>
          ))}
          <p className="text-small text-muted">
            Both? Pick contracts; you can add more job types later.
          </p>
        </div>
      )}
      {step === 2 && <WorkStatusStep {...fields} date={date} onDate={setDate} />}
      {step === 3 && <TitlesField {...fields} />}
      {step === 4 && (
        <>
          <PlacesField {...fields} />
          <WorkplaceField {...fields} />
        </>
      )}
      {step === 5 &&
        (student ? (
          <JobTypesField {...fields} choices={STUDENT_JOB_TYPES} />
        ) : (
          <>
            <JobTypesField {...fields} choices={CONTRACT_JOB_TYPES} />
            <TaxTermsField {...fields} />
            <RateFloorsField {...fields} />
          </>
        ))}
      {step === 6 && (
        <>
          <SkillsField {...fields} />
          <p className="text-muted">
            A resume is optional. With one, we read your skills and dates for you.
          </p>
          <ResumesSection />
        </>
      )}
      {step === 7 && (
        <>
          {/* It ends with one real action (save or pass a first match) or Skip; the time it
              took is measured, never guessed. */}
          {finishedAt !== null ? (
            <p className="font-medium">
              {doneIn === null
                ? "Done."
                : doneIn < 1
                  ? "Done in under a minute."
                  : `Done in ${minutes(doneIn)}.`}
            </p>
          ) : (
            <p className="flex flex-wrap items-center gap-3">
              Save or pass one job to finish.
              <button
                type="button"
                onClick={() => setSkippedAt(Date.now())}
                className="text-small text-muted underline"
              >
                Skip
              </button>
            </p>
          )}
          {matches}
          {savedDraft && (
            <OnboardingChoices
              saved={savedDraft}
              before={before}
              onUndo={async (next) => (await save(next)).ok}
            />
          )}
          <OnboardingPreset />
          <div className="flex flex-wrap gap-3">
            <Link to="/" className="font-medium text-primary underline">
              Go to Today
            </Link>
            <Link to="/jobs" className="font-medium text-primary underline">
              See all jobs
            </Link>
          </div>
        </>
      )}

      {step < 7 && (
        <div className="flex flex-wrap items-center gap-3">
          {step > 1 && <SecondaryButton onClick={() => goTo(step - 1)}>Back</SecondaryButton>}
          {step > 2 && step < 5 && (
            <PrimaryButton onClick={() => goTo(step + 1)}>Next</PrimaryButton>
          )}
          {(step === 2 || step === 5) && <PrimaryButton onClick={nextChecked}>Next</PrimaryButton>}
          {step === 6 && (
            <PrimaryButton busy={saving || putDate.isPending} onClick={() => void finish()}>
              {saving ? "Saving…" : "Save and see my matches"}
            </PrimaryButton>
          )}
          <Link
            to="/"
            onClick={forgetWelcomeAnswers}
            className="ml-auto text-small text-muted underline"
          >
            Skip for now
          </Link>
          <output className="basis-full">{message}</output>
        </div>
      )}
    </div>
  );
}

/** The welcome steps; `matches` is the last step's list of jobs. */
export function Onboarding({ matches }: { matches: ReactNode }) {
  const { profiles, profile, preferences } = useDefaultProfile();
  if (profiles.isError || (profile && preferences.isError)) {
    return (
      <p role="alert">
        We could not load your profile.{" "}
        <Link to="/" className="underline">
          Go to Today
        </Link>
      </p>
    );
  }
  if (profiles.isPending || (profile && preferences.isPending)) {
    return <p className="text-muted">Loading…</p>;
  }
  return (
    <Steps
      profileId={profile?.id}
      initial={preferences.data ?? EMPTY_PREFERENCES}
      matches={matches}
    />
  );
}
