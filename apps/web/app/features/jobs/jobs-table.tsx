import type { JobCard } from "@careeros/api-client";
import { Fragment, useEffect, useState } from "react";

import { LogoTile } from "../../components/logo-tile";

import { FIT_LABELS, formatPay, honestyLine, kindLabel, shownFit } from "./format";

// Jobs v3 (design-v3/jobs.html): a sortable table of the deal, real API data only. No vendor
// cut, no market band and no invented match parts: the match shows each fact the API judged.

const STAFFING = new Set([
  "staffing_agency",
  "prime_vendor",
  "implementation_partner",
  "consulting",
]);
const DAY = 86_400_000;

type SortKey = "title" | "vendor" | "tax" | "rate" | "match" | "age";
type Sort = { key: SortKey; down: boolean } | null;

function vendorOf(job: JobCard): { name: string; note: string | null } {
  const kind = job.company?.kind;
  if (kind === "employer") return { name: "Direct employer", note: null };
  const name = job.company?.name ?? job.company_as_given.value ?? "Not stated";
  return { name, note: kind && STAFFING.has(kind) ? kindLabel(kind) : null };
}

function rateOf(job: JobCard): number | null {
  const amount = job.pay?.max?.amount ?? job.pay?.min?.amount;
  return amount ? Number(amount) : null;
}

function ageOf(job: JobCard, now: Date): number {
  return Math.max(
    0,
    Math.floor((now.getTime() - Date.parse(job.posted_at ?? job.first_seen_at)) / DAY),
  );
}

/** Highest first when down; a job without the value always goes last. */
function sortBy(jobs: JobCard[], sort: Sort, now: Date): JobCard[] {
  if (!sort) return jobs;
  const value = (job: JobCard): number | string | null => {
    if (sort.key === "title") return job.title.toLowerCase();
    if (sort.key === "vendor") return vendorOf(job).name.toLowerCase();
    if (sort.key === "tax") return (job.tax_terms.value ?? []).join(",") || null;
    if (sort.key === "rate") return rateOf(job);
    if (sort.key === "match") return shownFit(job)?.score ?? null;
    return ageOf(job, now);
  };
  return [...jobs].sort((a, b) => {
    const [x, y] = [value(a), value(b)];
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    const order = x < y ? -1 : x > y ? 1 : 0;
    return sort.down ? -order : order;
  });
}

const OPEN: Record<NonNullable<JobCard["open_to_you"]>["state"], string> = {
  open: "Open to you",
  check: "Check",
  not_open: "Not open to you",
};

type Reason = NonNullable<ReturnType<typeof shownFit>>["reasons"][number];

/** One mark per fact the API judged (match, miss or check), never invented match parts. */
export function FactMarks({ reasons }: { reasons: Reason[] }) {
  return (
    <>
      <span className="sr-only">
        {`Match facts: ${reasons.map((r) => `${r.fact} ${r.status}`).join(", ")}`}
      </span>
      <span aria-hidden="true" className="inline-flex gap-0.5">
        {reasons.map((r) => (
          <span
            key={r.fact}
            className={`h-1.5 w-2.5 rounded-sm ${
              r.status === "match"
                ? "bg-primary"
                : r.status === "miss"
                  ? "bg-warn"
                  : "bg-line-strong"
            }`}
          />
        ))}
      </span>
    </>
  );
}

const COLUMNS: { label: string; key?: SortKey }[] = [
  { label: "Select" },
  { label: "Title · end client", key: "title" },
  { label: "Vendor", key: "vendor" },
  { label: "Tax term", key: "tax" },
  { label: "Rate · source", key: "rate" },
  { label: "Match", key: "match" },
  { label: "Open to you" },
  { label: "Age", key: "age" },
  { label: "Ghost" },
  { label: "Details" },
];

type Props = {
  jobs: JobCard[];
  selected: ReadonlySet<string>;
  onSelect: (id: string, on: boolean) => void;
  now: Date;
  /** The job whose deal sheet is open, and how to open one. */
  current?: string | null;
  onOpen?: (id: string) => void;
  /** Tighter rows without the end-client line (the design's Compact). */
  compact?: boolean;
};

export function JobsTable({
  jobs,
  selected,
  onSelect,
  now,
  current = null,
  onOpen,
  compact = false,
}: Props) {
  const [sort, setSort] = useState<Sort>(null);
  const [open, setOpen] = useState<string | null>(null);
  const shown = sortBy(jobs, sort, now);
  // Keys as in the design: j / k move the open row in the order shown, x picks it, e expands it.
  // On window like the shell's list keys; typing in a field never moves anything.
  useEffect(() => {
    if (!onOpen) return;
    const keys = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      const at = shown.findIndex((job) => job.id === current);
      if (event.key === "j" || event.key === "k") {
        const step = event.key === "j" ? 1 : -1;
        const next = shown[at < 0 ? 0 : Math.min(shown.length - 1, Math.max(0, at + step))];
        if (next) onOpen(next.id);
      } else if (event.key === "x" && current) {
        onSelect(current, !selected.has(current));
      } else if (event.key === "e" && current) {
        setOpen((was) => (was === current ? null : current));
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [shown, current, onOpen, onSelect, selected]);
  return (
    <div className="overflow-x-auto rounded-card border border-line bg-surface">
      <table className="w-full text-left text-small tabular-nums">
        <thead className="bg-soft text-muted">
          <tr>
            {COLUMNS.map(({ label, key }) => {
              const on = key && sort?.key === key;
              return (
                <th
                  key={label}
                  scope="col"
                  aria-sort={on ? (sort.down ? "descending" : "ascending") : undefined}
                  className="px-2 py-2 font-semibold"
                >
                  {key ? (
                    <button
                      type="button"
                      aria-label={`Sort by ${label}`}
                      // Text first sorts A to Z; numbers first show the highest.
                      onClick={() =>
                        setSort(
                          on
                            ? { key, down: !sort.down }
                            : { key, down: key === "rate" || key === "match" },
                        )
                      }
                      className="inline-flex min-h-11 items-center gap-1 text-left"
                    >
                      {label}
                      {on && <span aria-hidden="true">{sort.down ? "▼" : "▲"}</span>}
                    </button>
                  ) : (
                    <span className={label === "Select" || label === "Details" ? "sr-only" : ""}>
                      {label}
                    </span>
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {shown.map((job) => (
            <Row
              key={job.id}
              job={job}
              now={now}
              picked={selected.has(job.id)}
              onSelect={onSelect}
              isCurrent={current === job.id}
              onOpen={onOpen}
              compact={compact}
              expanded={open === job.id}
              onExpand={() => setOpen(open === job.id ? null : job.id)}
            />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Row({
  job,
  now,
  picked,
  onSelect,
  expanded,
  onExpand,
  isCurrent,
  onOpen,
  compact,
}: {
  job: JobCard;
  now: Date;
  picked: boolean;
  onSelect: Props["onSelect"];
  expanded: boolean;
  onExpand: () => void;
  isCurrent: boolean;
  onOpen: Props["onOpen"];
  compact: boolean;
}) {
  const fit = shownFit(job);
  const vendor = vendorOf(job);
  const company = job.company?.name ?? job.company_as_given.value;
  const ghost = job.quality_flags.find((f) => f.code === "ghost_evergreen");
  const client = job.end_client.value;
  return (
    <Fragment>
      <tr
        aria-current={isCurrent ? "true" : undefined}
        // The open row carries a left bar, as in the design; picked rows are tinted.
        className={`border-t border-line ${isCurrent ? "shadow-[inset_3px_0_0_var(--color-primary)]" : ""} ${picked ? "bg-primary-soft" : ""} ${job.closed ? "text-muted" : ""}`}
      >
        <td className="px-2 py-1">
          <label className="inline-flex min-h-11 min-w-11 items-center justify-center">
            <input
              type="checkbox"
              aria-label={`Select ${job.title}`}
              checked={picked}
              onChange={(event) => onSelect(job.id, event.target.checked)}
              className="size-4"
            />
          </label>
        </td>
        <td className="px-2 py-1">
          {onOpen ? (
            <button
              type="button"
              aria-label={`Open ${job.title}`}
              onClick={() => onOpen(job.id)}
              className="min-h-11 text-left font-semibold text-primary underline"
            >
              <bdi>{job.title}</bdi>
            </button>
          ) : (
            <bdi className="font-semibold">{job.title}</bdi>
          )}
          {client && !compact && (
            <span className="block text-muted">
              <bdi>{client}</bdi>
            </span>
          )}
        </td>
        <td className="px-2 py-1">
          <span className="flex items-center gap-2">
            {company && <LogoTile name={company} small />}
            <bdi>{vendor.name}</bdi>
          </span>
          {vendor.note && <span className="block text-muted">{vendor.note}</span>}
        </td>
        <td className="px-2 py-1">
          {(job.tax_terms.value ?? []).join(", ").toUpperCase() || "Not stated"}
        </td>
        <td className="px-2 py-1">
          {job.pay ? (
            <>
              <span className="font-semibold">{formatPay(job.pay)}</span>
              <span className="block text-muted">
                {job.pay.quote ? "from the posting" : "from the job board"}
              </span>
            </>
          ) : (
            <span className="text-muted">Not stated</span>
          )}
        </td>
        <td className="px-2 py-1">
          {fit ? (
            <span className="inline-flex items-center gap-2">
              <span className="font-semibold">{fit.score}</span>
              <FactMarks reasons={fit.reasons} />
            </span>
          ) : (
            <span className="text-muted">—</span>
          )}
        </td>
        <td className="px-2 py-1">
          {job.open_to_you ? (
            OPEN[job.open_to_you.state]
          ) : (
            <span className="text-muted">Not set</span>
          )}
        </td>
        <td className="px-2 py-1">{ageOf(job, now)}d</td>
        <td className="px-2 py-1">
          {ghost ? ghost.reason : <span className="text-muted">No sign</span>}
        </td>
        <td className="px-2 py-1">
          <button
            type="button"
            aria-label={`Details for ${job.title}`}
            aria-expanded={expanded}
            onClick={onExpand}
            className="inline-flex min-h-11 min-w-11 items-center justify-center"
          >
            <span aria-hidden="true" className={expanded ? "rotate-90" : ""}>
              ›
            </span>
          </button>
        </td>
      </tr>
      {expanded && (
        <tr className="bg-soft">
          <td colSpan={COLUMNS.length} className="px-4 py-3">
            {fit ? (
              <>
                <p className="font-semibold">
                  Why {fit.score} · {FIT_LABELS[fit.label]} (estimate)
                </p>
                <ul className="mt-1 flex flex-col gap-0.5">
                  {fit.reasons.map((r) => (
                    <li key={r.fact}>{r.text}</li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-muted">No match estimate for this job.</p>
            )}
            {honestyLine(job) && <p className="mt-2 text-muted">{honestyLine(job)}</p>}
          </td>
        </tr>
      )}
    </Fragment>
  );
}
