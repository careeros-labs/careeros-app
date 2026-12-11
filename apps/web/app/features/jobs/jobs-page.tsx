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
import {
  type JobFilters,
  hasFilters,
  myFloor,
  myJobFilters,
  readFilters,
  writeFilters,
} from "./filters";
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
  // The router hands click handlers the address of the last render, so a click right after another
  // change (before React re-rendered) would build on a stale address. The address we just pushed
  // is the newest one until the router shows a new address of its own.
  // A slow search timer calls change() from an old render, so the newest shown address lives in a
  // ref too, never in the closure.
  const pending = useRef<URLSearchParams | null>(null);
  const shown = useRef(url);
  useEffect(() => {
    // The router shows a new address: whatever we pushed before it is no longer the newest.
    shown.current = url;
    pending.current = null;
  }, [url]);
  const newest = () => pending.current ?? shown.current;
  const push = (params: URLSearchParams) => {
    pending.current = params;
    setUrl(params);
  };
  const wide = useWideScreen();
  const focusRef = useRef(false);
  const save = useSaveJob();
  useListKeys({
    s: (id) => save.mutate({ data: { job_id: id } }),
    // The same Pass button the row has: it asks for a reason, then says "Passed" with Undo.
    p: (_, item) => item.querySelector<HTMLElement>('button[aria-label^="Pass "]')?.click(),
  });
  // A POST, but read once per opening of the list: filters, paging and a refocus never move the
  // visit again, so the "New" marks stay.
  const visit = useQuery({
    queryKey: ["jobs-visit"],
    queryFn: () => visitJobs(),
    staleTime: Infinity,
  });
  const newCount = visit.data?.count ?? 0;
  const onlyNew = url.get("since") === "last_visit";

  // Students and new graduates get "Entry level" first; everyone else the contract tax terms.
  const { profiles, profile, preferences } = useDefaultProfile();
  const prefs = preferences.data;
  // Contracts first: with no filter in the address, the saved job types and tax terms are the
  // start. "?mine=off" is the person taking them away. An address with filters always wins.
  const withMine = (params: URLSearchParams): JobFilters => {
    const asked = readFilters(params);
    return hasFilters(asked) || params.get("mine") === "off"
      ? asked
      : { ...asked, ...myJobFilters(prefs) };
  };
  const filters = withMine(url);
  // Until the saved choices are known, the list would flash every job first.
  const waiting =
    !hasFilters(readFilters(url)) && (profiles.isPending || (!!profile && preferences.isPending));
  const types = filters.employment_type ?? [];
  const contractOnly = types.length > 0 && types.every((t) => t.startsWith("contract"));
  // Saved contract choices when there are some; otherwise contract and contract-to-hire.
  const mySaved = myJobFilters(prefs);
  const contractFilters: JobFilters = mySaved?.employment_type?.some((t) =>
    t.startsWith("contract"),
  )
    ? mySaved
    : { employment_type: ["contract", "contract_to_hire"] };
  // Anything that shows every job also says so, or the saved choices would come back.
  const writeAll = (next: JobFilters) => {
    const params = writeFilters(next, newest());
    if (!hasFilters(next) && myJobFilters(prefs)) params.set("mine", "off");
    push(params);
  };
  const student =
    prefs?.work_status === "opt" || (prefs?.employment_types ?? []).includes("internship");
  const asked = url.get("view");
  const view = asked === "cards" || asked === "table" ? asked : "list";
  const compact = url.get("density") === "compact";
  // ?job= is the old address of a job beside the list; it opens the same way.
  const openId = url.get("open") ?? url.get("job");

  // Merged into the newest URL, so a late debounced edit never undoes a newer click.
  const change = (changed: JobFilters) => {
    const current = newest();
    const next = { ...withMine(current), ...changed };
    const params = writeFilters(next, current);
    if (!hasFilters(next) && myJobFilters(prefs)) params.set("mine", "off");
    push(params);
  };

  function withParam(key: string, value: string | null): URLSearchParams {
    const next = new URLSearchParams(newest());
    if (value === null) next.delete(key);
    else next.set(key, value);
    return next;
  }

  // Another view closes the open job: the router hands click handlers the address of the last
  // render, so a quick Esc then Cards would otherwise put ?open= back.
  function chooseView(value: string | null) {
    const next = withParam("view", value);
    next.delete("open");
    next.delete("job");
    push(next);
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
        next.delete("open");
        next.delete("job");
        return next;
      });
    };
    window.addEventListener("keydown", flip);
    return () => window.removeEventListener("keydown", flip);
  }, [wide, setUrl]);

  // The owner's one detail pattern: ?open=<id> from every view, so Back closes it.
  function jobHref(id: string | null): string {
    const next = withParam("open", id);
    next.delete("job");
    const query = next.toString();
    return query ? `?${query}` : "?";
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
            onClick={() => writeAll({ sort: filters.sort })}
            className="inline-flex min-h-11 items-center font-medium text-primary underline"
          >
            Clear filters
          </button>
        )}
        {(onlyNew || newCount > 0) && (
          <Chip
            selected={onlyNew}
            onClick={() => push(withParam("since", onlyNew ? null : "last_visit"))}
          >
            New since your last visit ({newCount})
          </Chip>
        )}
        {wide ? <MoreMenu>{moreLinks}</MoreMenu> : moreLinks}
        <fieldset className="ml-auto flex gap-1.5">
          <legend className="sr-only">View</legend>
          <Chip kind="choice" selected={view === "list"} onClick={() => chooseView(null)}>
            List
          </Chip>
          <Chip kind="choice" selected={view === "cards"} onClick={() => chooseView("cards")}>
            Cards
          </Chip>
          <Chip kind="choice" selected={view === "table"} onClick={() => chooseView("table")}>
            Table
          </Chip>
        </fieldset>
        {view === "table" && (
          <fieldset className="flex gap-1.5">
            <legend className="sr-only">Density</legend>
            <Chip
              kind="choice"
              selected={!compact}
              onClick={() => push(withParam("density", null))}
            >
              Roomy
            </Chip>
            <Chip
              kind="choice"
              selected={compact}
              onClick={() => push(withParam("density", "compact"))}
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
      {/* A phone shows the open job full screen; the search waits behind Back. */}
      <div hidden={Boolean(openId) && !wide} className="flex flex-col gap-3 md:gap-2">
        {/* Jobs v3: saved views as tabs with real counts; on a phone they stay in Saved searches. */}
        {wide && (
          <SavedViewTabs
            current={filters}
            onPick={(picked) => writeAll({ ...picked, sort: filters.sort })}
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
          toggle={
            <>
              <Chip
                kind="choice"
                selected={contractOnly}
                onClick={() => change({ tax_terms: undefined, ...contractFilters })}
              >
                Contract only
              </Chip>
              <Chip
                kind="choice"
                selected={!filters.employment_type?.length && !filters.tax_terms?.length}
                onClick={() => change({ employment_type: undefined, tax_terms: undefined })}
              >
                All
              </Chip>
            </>
          }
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
      <div className="lg:mt-4">
        {!waiting && (
          <JobResults
            filters={filters}
            onlyNew={onlyNew}
            newSince={visit.isPending ? undefined : (visit.data?.since ?? null)}
            // A wide table does not fit a phone (design v3): the same jobs as cards there.
            view={view === "table" && !wide ? "cards" : view}
            openId={openId}
            wide={wide}
            focusRef={focusRef}
            jobHref={jobHref}
            onPick={() => (focusRef.current = true)}
            onShowBelow={() => change({ min_rate: undefined, min_rate_unit: undefined })}
            floors={prefs?.rate_floors ?? []}
            compact={compact}
            onClear={() => writeAll({ sort: filters.sort })}
            more={
              !wide && (
                <More>
                  {savedSearches}
                  {extras}
                </More>
              )
            }
          />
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
