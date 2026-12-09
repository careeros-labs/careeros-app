import type { ApplicationOut } from "@careeros/api-client";
import { Fragment, useState } from "react";
import { Link } from "react-router";

import { Term } from "../../components/term";
import { daysAgo } from "../../lib/days-ago";
import type { GlossaryWord } from "../../lib/glossary";
import { STAGE_LABELS } from "../../lib/stages";
import { RoundsPanel } from "./rounds-panel";
import { StageSelect } from "./stage-select";
import { TimelinePanel } from "./timeline-panel";

type ViewProps = {
  items: ApplicationOut[];
  onMoved: (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;
};

export function ApplicationsTable({ items, onMoved }: ViewProps) {
  const [now] = useState(() => new Date());
  const [open, setOpen] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<string | null>(null);
  return (
    // On a narrow screen the table scrolls inside its own box, never the whole page (WCAG 1.4.10 allows it for tables).
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-y-1 text-left">
        <thead className="text-small text-muted">
          <tr>
            <th className="px-3 py-2 font-medium">Job</th>
            <th className="px-3 py-2 font-medium">Company</th>
            <th className="px-3 py-2 font-medium">Stage</th>
            <th className="px-3 py-2 font-medium">Changed</th>
            <th className="px-3 py-2 font-medium">Interviews</th>
            <th className="px-3 py-2 font-medium">History</th>
          </tr>
        </thead>
        <tbody>
          {items.map((application) => (
            <Fragment key={application.id}>
              <tr className="bg-surface" data-list-item={application.id}>
                <td className="rounded-l-2xl px-3 py-2">
                  {/* dir="auto" isolates the outside text like <bdi> does. */}
                  <Link
                    to={`/jobs/${application.job.id}`}
                    dir="auto"
                    className="font-medium underline"
                  >
                    {application.job.title}
                  </Link>
                </td>
                <td className="px-3 py-2">
                  <bdi>{application.job.company_name ?? "Not stated"}</bdi>
                </td>
                <td className="px-3 py-2">
                  <StageSelect application={application} onMoved={onMoved} />
                </td>
                <td className="px-3 py-2 text-small text-muted">
                  {daysAgo(application.stage_changed_at, now)}
                </td>
                <td className="px-3 py-2">
                  <button
                    type="button"
                    aria-expanded={open === application.id}
                    aria-controls={`rounds-${application.id}`}
                    aria-label={`Rounds for ${application.job.title}`}
                    onClick={() => setOpen(open === application.id ? null : application.id)}
                    className="min-h-6 font-medium underline"
                  >
                    Rounds
                  </button>
                </td>
                <td className="rounded-r-2xl px-3 py-2">
                  <button
                    type="button"
                    aria-expanded={timeline === application.id}
                    aria-controls={`timeline-${application.id}`}
                    aria-label={`Timeline for ${application.job.title}`}
                    onClick={() => setTimeline(timeline === application.id ? null : application.id)}
                    className="min-h-6 font-medium underline"
                  >
                    Timeline
                  </button>
                </td>
              </tr>
              {open === application.id && (
                <tr id={`rounds-${application.id}`}>
                  <td colSpan={6} className="px-3">
                    <RoundsPanel application={application} />
                  </td>
                </tr>
              )}
              {timeline === application.id && (
                <tr id={`timeline-${application.id}`}>
                  <td colSpan={6} className="px-3">
                    <TimelinePanel application={application} />
                  </td>
                </tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const STAGE_WORDS: Partial<Record<ApplicationOut["stage"], GlossaryWord>> = {
  submitted_by_vendor: "vendor",
  ghosted: "ghosted",
};

// No drag: every card has the same Stage dropdown, so nothing needs a mouse (WCAG 2.5.7).
export function ApplicationsBoard({
  items,
  onMoved,
  stages,
}: ViewProps & { stages: ApplicationOut["stage"][] }) {
  return (
    <div className="flex gap-3 overflow-x-auto pb-2">
      {stages.map((stage) => (
        <section
          key={stage}
          aria-labelledby={`column-${stage}`}
          className="flex w-64 shrink-0 flex-col gap-2 rounded-card bg-soft p-3"
        >
          <h2 id={`column-${stage}`} className="font-semibold">
            {STAGE_WORDS[stage] ? (
              <Term word={STAGE_WORDS[stage]}>{STAGE_LABELS[stage]}</Term>
            ) : (
              STAGE_LABELS[stage]
            )}
          </h2>
          {items
            .filter((application) => application.stage === stage)
            .map((application) => (
              <article
                key={application.id}
                data-list-item={application.id}
                className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-3"
              >
                <Link to={`/jobs/${application.job.id}`} className="font-medium underline">
                  <bdi>{application.job.title}</bdi>
                </Link>
                <bdi className="text-small text-muted">
                  {application.job.company_name ?? "Company not stated"}
                </bdi>
                <StageSelect application={application} onMoved={onMoved} />
              </article>
            ))}
        </section>
      ))}
    </div>
  );
}
