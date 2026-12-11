import type { ApplicationOut, ContractOut } from "@careeros/api-client";
import { useState } from "react";
import { Link } from "react-router";

import { LogoTile } from "../../components/logo-tile";
import { Term } from "../../components/term";
import { daysAgo } from "../../lib/days-ago";
import { ContractCells, ContractHeaders } from "../money/contract-columns";
import type { GlossaryWord } from "../../lib/glossary";
import { STAGE_LABELS } from "../../lib/stages";
import { COLUMNS, type Column } from "./list-settings";
import { StageHeading } from "./stage-heading";
import { StageSelect } from "./stage-select";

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
  const shows = (column: Column) => columns.includes(column);
  const allChosen = items.length > 0 && items.every((a) => selection.has(a.id));
  const toggle = (id: string, on: boolean) => {
    const next = new Set(selection);
    if (on) next.add(id);
    else next.delete(id);
    onSelect?.(next);
  };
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
          </tr>
        </thead>
        <tbody>
          {items.map((application) => (
            <tr key={application.id} className="bg-surface" data-list-item={application.id}>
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
                  <span className="flex items-center gap-2">
                    {application.job.company_name && (
                      <LogoTile name={application.job.company_name} small />
                    )}
                    <bdi>{application.job.company_name ?? "Not stated"}</bdi>
                  </span>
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
              <td className="rounded-r-2xl px-3 py-2" hidden={!shows("interviews")}>
                {/* Rounds and the history live in the detail (one pattern, no rows opening below). */}
                <Link
                  to={openHref(application.id)}
                  aria-label={`Rounds for ${application.job.title}`}
                  className="inline-flex min-h-6 items-center font-medium underline"
                >
                  Rounds
                </Link>
              </td>
            </tr>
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
          <StageHeading stage={stage} id={`column-${stage}`}>
            {STAGE_WORDS[stage] ? (
              <Term word={STAGE_WORDS[stage]}>{STAGE_LABELS[stage]}</Term>
            ) : (
              STAGE_LABELS[stage]
            )}
          </StageHeading>
          {items
            .filter((application) => application.stage === stage)
            .map((application) => (
              <article
                key={application.id}
                data-list-item={application.id}
                className="flex flex-col gap-2 rounded-card border border-line bg-surface p-3"
              >
                <span className="flex items-center gap-2">
                  {application.job.company_name && (
                    <LogoTile name={application.job.company_name} small />
                  )}
                  <Link
                    to={openHref(application.id)}
                    aria-label={`Open ${application.job.title}`}
                    className="font-medium underline"
                  >
                    <bdi>{application.job.title}</bdi>
                  </Link>
                </span>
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
