import { useGetMe, visitJobs } from "@careeros/api-client";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef } from "react";
import { Link, useSearchParams } from "react-router";

import { Chip } from "../../components/chip";
import { SearchBar } from "../../components/search-bar";
import { useDefaultProfile } from "../../lib/default-profile";
import { letterKeysOn } from "../../lib/letter-keys";
import { useListKeys } from "../../shell/list-keys";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { isTyping } from "../../shell/shortcuts";
import { AddJob } from "./add-job";
import { CompareBar } from "./compare-picker";
import { Excludes } from "./excludes";
import { FilterBar } from "./filter-bar";
import { type JobFilters, hasFilters, myFloor, readFilters, writeFilters } from "./filters";
import { JobDetail } from "./job-detail";
import { JobResults } from "./job-results";
import { useSaveJob } from "./save-button";
import { SaveSearch } from "./save-search";
import { SavedViewTabs } from "./saved-view-tabs";
import { SearchTips } from "./search-tips";
import { useWideScreen } from "./use-wide-screen";

const jobs = placeById("jobs");

export function JobsPage() {
  const me = useGetMe();
  const [url, setUrl] = useSearchParams();
  const wide = useWideScreen();
  const focusRef = useRef(false);
  const save = useSaveJob();
  useListKeys({ s: (id) => save.mutate({ data: { job_id: id } }) });
  // A POST, but read once per opening of the list: filters, paging and a refocus never move the
  // visit again, so the "New" marks stay.
  const visit = useQuery({
    queryKey: ["jobs-visit"],
    queryFn: () => visitJobs(),
    staleTime: Infinity,
  });
  const newCount = visit.data?.count ?? 0;
  const onlyNew = url.get("since") === "last_visit";

  const filters = readFilters(url);
  // Students and new graduates get "Entry level" first; everyone else the contract tax terms.
  const prefs = useDefaultProfile().preferences.data;
  const student =
    prefs?.work_status === "opt" || (prefs?.employment_types ?? []).includes("internship");
  const asked = url.get("view");
  const view = asked === "cards" || asked === "table" ? asked : "list";
  const compact = url.get("density") === "compact";
  const selected = url.get("job");
  const split = view === "list" && wide;

  // Merged into the newest URL, so a late debounced edit never undoes a newer click.
  const change = (changed: JobFilters) =>
    setUrl((current) => writeFilters({ ...readFilters(current), ...changed }, current));

  function withParam(key: string, value: string | null): URLSearchParams {
    const next = new URLSearchParams(url);
    if (value === null) next.delete(key);
    else next.set(key, value);
    return next;
  }

  // V flips cards and table (design v3); a phone has no table, so only on a wide screen.
  useEffect(() => {
    if (!wide) return;
    const flip = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "v" || event.metaKey || event.ctrlKey || event.altKey) return;
      if (!letterKeysOn() || isTyping(event.target) || document.querySelector("dialog[open]"))
        return;
      setUrl((current) => {
        const next = new URLSearchParams(current);
        next.set("view", current.get("view") === "table" ? "cards" : "table");
        return next;
      });
    };
    window.addEventListener("keydown", flip);
    return () => window.removeEventListener("keydown", flip);
  }, [wide, setUrl]);

  // Side by side the job opens next to the list; otherwise it is its own page with the same filters.
  function jobHref(id: string): string {
    if (split) return `?${withParam("job", id)}`;
    const query = withParam("job", null).toString();
    return `/jobs/${id}${query ? `?${query}` : ""}`;
  }

  if (me.data && !me.data.flags.jobs) {
    return <PageHeader title={jobs.label} purpose="Jobs is not turned on for your account yet." />;
  }

  // Research/10: on a phone the first job starts high up, so these fold into one "More".
  const savedSearches = (
    <Link
      to="/saved-searches"
      className="inline-flex min-h-11 items-center font-medium text-primary underline"
    >
      Saved searches
    </Link>
  );
  const moreLinks = (
    <>
      <Link
        to="/saved-searches#watchlist"
        className="inline-flex min-h-11 items-center text-small text-primary underline"
      >
        Edit watchlist
      </Link>
      <Link
        to="/jobs/passed"
        className="inline-flex min-h-11 items-center font-medium text-primary underline"
      >
        Passed jobs
      </Link>
      <Link
        to="/jobs/before"
        className="inline-flex min-h-11 items-center font-medium text-primary underline"
      >
        Before it is posted
      </Link>
      <Link
        to="/jobs/paste"
        className="inline-flex min-h-11 items-center font-medium text-primary underline"
      >
        Paste a job post
      </Link>
    </>
  );
  const extras = (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {/* Owner's screenshot: the toolbar took ~400 px; how-to-search and hidden words fold into one. */}
        <details className="text-small open:basis-full">
          <summary className="inline-flex min-h-11 cursor-pointer items-center font-medium text-primary">
            Search options
          </summary>
          <div className="flex flex-col gap-2 pt-2">
            <SearchTips />
            <Excludes />
          </div>
        </details>
        <AddJob />
        {hasFilters(filters) && (
          <button
            type="button"
            onClick={() => setUrl(writeFilters({ sort: filters.sort }, url))}
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Clear filters
          </button>
        )}
        {(onlyNew || newCount > 0) && (
          <Chip
            selected={onlyNew}
            onClick={() => setUrl(withParam("since", onlyNew ? null : "last_visit"))}
          >
            New since your last visit ({newCount})
          </Chip>
        )}
        {wide ? <MoreMenu>{moreLinks}</MoreMenu> : moreLinks}
        <fieldset className="ml-auto flex gap-1.5">
          <legend className="sr-only">View</legend>
          <Chip
            kind="choice"
            selected={view === "list"}
            onClick={() => setUrl(withParam("view", null))}
          >
            List
          </Chip>
          <Chip
            kind="choice"
            selected={view === "cards"}
            onClick={() => setUrl(withParam("view", "cards"))}
          >
            Cards
          </Chip>
          <Chip
            kind="choice"
            selected={view === "table"}
            onClick={() => setUrl(withParam("view", "table"))}
          >
            Table
          </Chip>
        </fieldset>
        {view === "table" && (
          <fieldset className="flex gap-1.5">
            <legend className="sr-only">Density</legend>
            <Chip
              kind="choice"
              selected={!compact}
              onClick={() => setUrl(withParam("density", null))}
            >
              Roomy
            </Chip>
            <Chip
              kind="choice"
              selected={compact}
              onClick={() => setUrl(withParam("density", "compact"))}
            >
              Compact
            </Chip>
          </fieldset>
        )}
        <SaveSearch filters={filters} />
      </div>
    </>
  );

  return (
    <>
      {/* A phone already names the page in the bottom bar; the heading stays for screen readers. */}
      <div className="max-lg:sr-only">
        <PageHeader title={jobs.label} purpose={jobs.purpose} />
      </div>
      {wide && <p className="-mt-3 mb-4">{savedSearches}</p>}
      <div className="flex flex-col gap-3 md:gap-2">
        {/* Jobs v3: saved views as tabs with real counts; on a phone they stay in Saved searches. */}
        {wide && (
          <SavedViewTabs
            current={filters}
            onPick={(picked) => setUrl(writeFilters({ ...picked, sort: filters.sort }, url))}
          />
        )}
        <SearchBar
          label="Search jobs"
          placeholder="Job title, skill or company"
          value={filters.q ?? ""}
          onSearch={(q) => change({ q })}
        />
        <FilterBar
          filters={filters}
          onChange={change}
          lead={student ? "level" : "tax"}
          floor={myFloor(prefs?.rate_floors ?? [], filters.tax_terms)}
        />
        {wide && extras}
        {/* Empty, it gives back the gap above it so it costs no height. */}
        <output className="empty:-mt-3">{save.isSuccess && "Saved to Applications."}</output>
        {save.isError && (
          <p role="alert" className="text-danger">
            Could not save. Try again.
          </p>
        )}
        <CompareBar />
      </div>
      <div className={`mt-2 grid gap-6 lg:mt-4 ${split ? "grid-cols-[420px_minmax(0,1fr)]" : ""}`}>
        <JobResults
          filters={filters}
          onlyNew={onlyNew}
          newSince={visit.isPending ? undefined : (visit.data?.since ?? null)}
          // A wide table does not fit a phone (design v3): the same jobs as cards there.
          view={view === "table" && !wide ? "cards" : view}
          selected={split ? selected : null}
          jobHref={jobHref}
          onPick={() => (focusRef.current = true)}
          onShowBelow={() => change({ min_rate: undefined, min_rate_unit: undefined })}
          floors={prefs?.rate_floors ?? []}
          compact={compact}
          onClear={() => setUrl(writeFilters({ sort: filters.sort }, url))}
          more={
            !wide && (
              <More>
                {savedSearches}
                {extras}
              </More>
            )
          }
        />
        {split && (
          <div className="sticky top-4 max-h-[calc(100dvh-2rem)] self-start overflow-y-auto rounded-card border border-line bg-surface p-6">
            {selected ? (
              <JobDetail
                key={selected}
                jobId={selected}
                listHref={`?${withParam("job", null)}`}
                focusRef={focusRef}
              />
            ) : (
              <p className="text-muted">Pick a job to see its details here.</p>
            )}
          </div>
        )}
      </div>
    </>
  );
}

/** Desktop: the rarely used links in one menu, so the toolbar stays one short row. */
function MoreMenu({ children }: { children: ReactNode }) {
  return (
    <details className="relative">
      <summary className="inline-flex min-h-11 cursor-pointer items-center font-medium text-primary">
        More ▾
      </summary>
      <div className="absolute top-full left-0 z-10 mt-1 flex w-max flex-col gap-1 rounded-card border border-line bg-surface p-3 shadow-sm">
        {children}
      </div>
    </details>
  );
}

/** Open, it takes a full line of its own under the count. */
function More({ children }: { children: ReactNode }) {
  return (
    <details className="open:basis-full">
      <summary className="inline-flex min-h-11 cursor-pointer items-center font-medium text-primary">
        More
      </summary>
      <div className="mt-2 flex flex-col gap-3">{children}</div>
    </details>
  );
}
