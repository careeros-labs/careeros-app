import type { ApplicationOut, ContractOut } from "@careeros/api-client";
import { Fragment, useState } from "react";
import { Link } from "react-router";

import { Term } from "../../components/term";
import { daysAgo } from "../../lib/days-ago";
import type { GlossaryWord } from "../../lib/glossary";
import { STAGE_LABELS } from "../../lib/stages";
import { COLUMNS, type Column } from "./list-settings";
import { ContractCells, ContractHeaders } from "../money/contract-columns";
import { RoundsPanel } from "./rounds-panel";
import { StageSelect } from "./stage-select";
import { TimelinePanel } from "./timeline-panel";

type ViewProps = {
  items: ApplicationOut[];
  /** Where an item opens beside a narrow list (?open=<id>). */
  openHref: (id: string) => string;
  onMoved: (updated: ApplicationOut, from: ApplicationOut["stage"]) => void;
};

type TableProps = ViewProps & {
  columns?: Column[];
  selection?: ReadonlySet<string>;
  onSelect?: (next: ReadonlySet<string>) => void;
  /** By application id: adds the contract columns; leave it out to hide them. */
  contracts?: Map<string, ContractOut>;
};

export function ApplicationsTable({
  items,
  openHref,
  onMoved,
  columns = COLUMNS,
  selection = new Set(),
  onSelect,
  contracts,
}: TableProps) {
  const [now] = useState(() => new Date());
  // The most columns a row can have: select, job, 5 chosen, history, and 4 contract ones.
  const span = contracts ? 12 : 8;
  const [open, setOpen] = useState<string | null>(null);
  const shows = (column: Column) => columns.includes(column);
  const allChosen = items.length > 0 && items.every((a) => selection.has(a.id));
  const toggle = (id: string, on: boolean) => {
    const next = new Set(selection);
    if (on) next.add(id);
    else next.delete(id);
    onSelect?.(next);
  };
  const [timeline, setTimeline] = useState<string | null>(null);
  return (
    // On a narrow screen the table scrolls inside its own box, never the whole page (WCAG 1.4.10 allows it for tables).
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-y-1 text-left">
        <thead className="text-small text-muted">
          <tr>
            {onSelect && (
              <th className="px-3 py-2">
                <input
                  type="checkbox"
                  aria-label="Select all shown"
                  checked={allChosen}
                  onChange={(event) =>
                    onSelect(new Set(event.target.checked ? items.map((a) => a.id) : []))
                  }
                  className="size-5"
                />
              </th>
            )}
            <th className="px-3 py-2 font-medium">Job</th>
            {shows("company") && <th className="px-3 py-2 font-medium">Company</th>}
            {shows("stage") && <th className="px-3 py-2 font-medium">Stage</th>}
            {shows("changed") && <th className="px-3 py-2 font-medium">Changed</th>}
            {shows("tags") && <th className="px-3 py-2 font-medium">Tags</th>}
            {contracts && <ContractHeaders />}
            {shows("interviews") && <th className="px-3 py-2 font-medium">Interviews</th>}
            <th className="px-3 py-2 font-medium">History</th>
          </tr>
        </thead>
        <tbody>
          {items.map((application) => (
            <Fragment key={application.id}>
              <tr className="bg-surface" data-list-item={application.id}>
                {onSelect && (
                  <td className="rounded-l-2xl px-3 py-2">
                    <input
                      type="checkbox"
                      aria-label={`Select ${application.job.title}`}
                      checked={selection.has(application.id)}
                      onChange={(event) => toggle(application.id, event.target.checked)}
                      className="size-5"
                    />
                  </td>
                )}
                <td className="px-3 py-2 first:rounded-l-2xl">
                  {/* dir="auto" isolates the outside text like <bdi> does. */}
                  <Link
                    to={openHref(application.id)}
                    aria-label={`Open ${application.job.title}`}
                    dir="auto"
                    className="font-medium underline"
                  >
                    {application.job.title}
                  </Link>
                </td>
                {shows("company") && (
                  <td className="px-3 py-2">
                    <bdi>{application.job.company_name ?? "Not stated"}</bdi>
                  </td>
                )}
                {shows("stage") && (
                  <td className="px-3 py-2">
                    <StageSelect application={application} onMoved={onMoved} />
                  </td>
                )}
                {shows("changed") && (
                  <td className="px-3 py-2 text-small text-muted">
                    {daysAgo(application.stage_changed_at, now)}
                  </td>
                )}
                {shows("tags") && (
                  <td className="px-3 py-2 text-small">
                    {application.tags.map((tag) => (
                      <bdi key={tag} className="mr-1 inline-block rounded-full bg-soft px-2">
                        {tag}
                      </bdi>
                    ))}
                  </td>
                )}
                {contracts && <ContractCells contract={contracts.get(application.id)} />}
                <td className="px-3 py-2" hidden={!shows("interviews")}>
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
                  <td colSpan={span} className="px-3">
                    <RoundsPanel application={application} />
                  </td>
                </tr>
              )}
              {timeline === application.id && (
                <tr id={`timeline-${application.id}`}>
                  <td colSpan={span} className="px-3">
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
  openHref,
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
                <Link
                  to={openHref(application.id)}
                  aria-label={`Open ${application.job.title}`}
                  className="font-medium underline"
                >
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
