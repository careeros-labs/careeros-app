import {
  ApiError,
  type JobDetail,
  type SkillAsked,
  getGetJobQueryKey,
  getGetPreferencesQueryKey,
  getSearchJobsQueryKey,
  useAddSkill,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { SecondaryButton } from "../../components/button";
import { useDefaultProfile } from "../../lib/default-profile";

function SkillList({
  label,
  skills,
  onAdd,
}: {
  label: string;
  skills: SkillAsked[];
  onAdd: ((name: string) => void) | null;
}) {
  if (!skills.length) return null;
  return (
    <div>
      <h4 className="text-small font-semibold text-muted">{label}</h4>
      <ul aria-label={label} className="mt-1 flex flex-col gap-2">
        {skills.map((skill) => (
          <li key={skill.name} className="flex flex-wrap items-start justify-between gap-2">
            <span>
              <span className="font-medium">{skill.name}</span>
              {skill.have && <span className="text-small text-ok"> · You have this</span>}
              <span className="block text-small text-muted">
                From the posting: “<bdi>{skill.quote}</bdi>”
              </span>
            </span>
            {!skill.have && onAdd && (
              <SecondaryButton
                aria-label={`I have this: ${skill.name}`}
                onClick={() => onAdd(skill.name)}
              >
                I have this
              </SecondaryButton>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** "You match 6 of 8 required skills", each skill with the posting's words. */
export function SkillCoverage({ job }: { job: JobDetail }) {
  const queryClient = useQueryClient();
  const { profile } = useDefaultProfile();
  const add = useAddSkill();
  const [status, setStatus] = useState("");
  const { required, nice_to_have: nice, summary } = job.skills;

  async function have(name: string) {
    try {
      await add.mutateAsync({ data: { skill: name } });
      setStatus(`Added ${name} to your skills.`);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: getGetJobQueryKey(job.id) }),
        queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey().slice(0, 1) }),
        profile &&
          queryClient.invalidateQueries({ queryKey: getGetPreferencesQueryKey(profile.id) }),
      ]);
    } catch (error) {
      const full = error instanceof ApiError && error.code === "validation_failed";
      setStatus(
        full ? "Your profile has 100 skills. Remove one first." : "Could not add. Try again.",
      );
    }
  }

  return (
    <section aria-labelledby="job-skills" className="rounded-card border border-line p-4">
      <h3 id="job-skills" className="font-semibold">
        Skills
      </h3>
      <p className="mt-1">{summary}</p>
      {!profile && (required.length > 0 || nice.length > 0) && (
        <Link to="/me" className="text-small text-primary underline">
          Add your skills in your profile
        </Link>
      )}
      <div className="mt-3 flex flex-col gap-3">
        <SkillList label="Required" skills={required} onAdd={profile ? have : null} />
        <SkillList label="Nice to have" skills={nice} onAdd={profile ? have : null} />
      </div>
      <output className="text-small text-muted">{status}</output>
    </section>
  );
}
