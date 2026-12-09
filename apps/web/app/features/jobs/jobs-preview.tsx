import { useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { SearchBar } from "../../components/search-bar";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { JobCard } from "./job-card";
import { PREVIEW_JOBS, WORK_TYPES } from "./preview-jobs";

const jobs = placeById("jobs");

export function JobsPreview() {
  const [params, setParams] = useSearchParams();
  // Same parameter name and lower-case values as the jobs search API, so links keep working later.
  const chosen = params.getAll("tax_terms");
  const shown = PREVIEW_JOBS.filter(
    (job) =>
      chosen.length === 0 ||
      (job.workType !== undefined && chosen.includes(job.workType.toLowerCase())),
  );

  function toggle(type: string) {
    setParams((current) => {
      const next = new URLSearchParams(current);
      if (chosen.includes(type)) next.delete("tax_terms", type);
      else next.append("tax_terms", type);
      return next;
    });
  }

  return (
    <>
      <PageHeader title={jobs.label} purpose={jobs.purpose} />
      <p className="mb-4 rounded-full bg-warn-bg px-4 py-2 text-warn">
        Preview: these are sample jobs, and search and the buttons do not work yet.
      </p>
      <SearchBar label="Search jobs" placeholder="Job title, skill or company" />
      <div className="my-6 flex flex-wrap gap-2" aria-label="Contract type">
        {WORK_TYPES.map((type) => (
          <Chip
            key={type}
            selected={chosen.includes(type.toLowerCase())}
            onClick={() => toggle(type.toLowerCase())}
          >
            {type}
          </Chip>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="text-muted">No sample jobs match these filters.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((job) => (
            <JobCard key={job.id} job={job} />
          ))}
        </div>
      )}
    </>
  );
}
