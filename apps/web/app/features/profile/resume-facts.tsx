import {
  type ResumeFact,
  getGetPreferencesQueryKey,
  getListProfilesQueryKey,
  getSearchJobsQueryKey,
  useAddSkill,
  useGetResumeProfileSuggestions,
  usePutPreferences,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { useDefaultProfile } from "../../lib/default-profile";
import { toDraft, toInput } from "./preferences";

const KIND = { title: "Job title", skill: "Skill", location: "Place" };
const SURENESS = { sure: "Sure", fairly_sure: "Fairly sure", estimate: "Estimate" };
const keyOf = (f: ResumeFact) => `${f.kind} ${f.value}`;

/** CO-PROF-01/02: titles and skills read from the newest resume. Nothing is saved until Add. */
export function ResumeFacts({ resumeId }: { resumeId: string }) {
  const queryClient = useQueryClient();
  const found = useGetResumeProfileSuggestions(resumeId);
  const { profile, preferences } = useDefaultProfile();
  const put = usePutPreferences();
  const addSkill = useAddSkill();
  const [skipped, setSkipped] = useState<string[]>([]);
  const [added, setAdded] = useState<string[]>([]);
  const [problem, setProblem] = useState("");

  const items = (found.data ?? []).filter((f) => !skipped.includes(keyOf(f)));
  if (found.isPending || found.isError || (items.length === 0 && added.length === 0)) return null;

  async function add(fact: ResumeFact): Promise<boolean> {
    setProblem("");
    try {
      if (fact.kind === "skill") {
        await addSkill.mutateAsync({ data: { skill: fact.value } });
      } else if (profile && preferences.data) {
        // The newest saved copy, so adding several facts in a row keeps all of them.
        const latest =
          queryClient.getQueryData<typeof preferences.data>(
            getGetPreferencesQueryKey(profile.id),
          ) ?? preferences.data;
        const draft = toDraft(latest);
        const next =
          fact.kind === "title"
            ? { titles: [...(draft.titles ?? []), fact.value] }
            : { places: [...(draft.places ?? []), fact.value] };
        const saved = await put.mutateAsync({
          profileId: profile.id,
          data: toInput({ ...draft, ...next }),
        });
        queryClient.setQueryData(getGetPreferencesQueryKey(profile.id), saved);
      } else {
        throw new Error("preferences not loaded");
      }
      setAdded((now) => [...now, keyOf(fact)]);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: getListProfilesQueryKey() }),
        queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() }),
        profile &&
          queryClient.invalidateQueries({ queryKey: getGetPreferencesQueryKey(profile.id) }),
        // Not the suggestions: an added fact stays on screen, marked "Added.", until you leave.
      ]);
      return true;
    } catch {
      setProblem("Could not save that. Try again.");
      return false;
    }
  }

  const sure = items.filter((f) => f.sureness === "sure" && !added.includes(keyOf(f)));
  async function acceptSure() {
    for (const fact of sure) if (!(await add(fact))) return;
  }

  return (
    <section aria-labelledby="resume-facts-heading" className="flex flex-col gap-3">
      <h3 id="resume-facts-heading" className="text-h3 font-semibold">
        Found on your resume
      </h3>
      {!profile ? (
        <p>Save what you are looking for first. Then you can add these to your profile.</p>
      ) : (
        <>
          <p className="text-muted">Check each one. Nothing is saved until you click Add.</p>
          {sure.length > 0 && (
            <SecondaryButton
              disabled={put.isPending || addSkill.isPending || !preferences.data}
              onClick={() => void acceptSure()}
            >
              Accept all sure facts
            </SecondaryButton>
          )}
          <ul className="flex flex-col gap-2">
            {items.map((fact) => (
              <li
                key={keyOf(fact)}
                className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-surface p-3"
              >
                <span className="text-small text-muted">{KIND[fact.kind]}</span>
                <bdi className="font-medium [overflow-wrap:anywhere]">{fact.value}</bdi>
                <span className="text-small text-muted">
                  {SURENESS[fact.sureness ?? "estimate"]}
                </span>
                <span className="text-small text-muted">From your resume line {fact.line}</span>
                {fact.quote && (
                  <q className="w-full text-small text-muted [overflow-wrap:anywhere]">
                    {fact.quote}
                  </q>
                )}
                {fact.source === "local_model" && (
                  <span className="text-small text-muted">(found by the model on this Mac)</span>
                )}
                {added.includes(keyOf(fact)) ? (
                  <span>Added.</span>
                ) : (
                  <>
                    <SecondaryButton
                      aria-label={`Add ${fact.kind} ${fact.value}`}
                      disabled={
                        put.isPending ||
                        addSkill.isPending ||
                        (fact.kind !== "skill" && !preferences.data)
                      }
                      onClick={() => void add(fact)}
                    >
                      Add
                    </SecondaryButton>
                    <SecondaryButton
                      aria-label={`Skip ${fact.kind} ${fact.value}`}
                      onClick={() => setSkipped((now) => [...now, keyOf(fact)])}
                    >
                      Skip
                    </SecondaryButton>
                  </>
                )}
              </li>
            ))}
          </ul>
          {problem && <p role="alert">{problem}</p>}
        </>
      )}
    </section>
  );
}
