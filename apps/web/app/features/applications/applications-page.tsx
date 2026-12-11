import {
  type ApplicationOut,
  getListApplicationsQueryKey,
  listApplications,
  useGetMe,
  useListFollowUps,
  useUpdateApplication,
} from "@careeros/api-client";
import { keepPreviousData, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { Chip } from "../../components/chip";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { STAGE_LABELS } from "../../lib/stages";
import { PageHeader } from "../../shell/page-header";
import { useApplicationContracts } from "../money/contract-columns";
import { placeById } from "../../shell/places";
import { useWideScreen } from "../jobs/use-wide-screen";
import { ApplicationDetail, NarrowList } from "./application-detail";
import { useApplicationKeys } from "./application-keys";
import { ApplicationsList } from "./application-list";
import { ApplicationsBoard, ApplicationsTable } from "./application-views";
import { BulkBar } from "./bulk-bar";
import { InterviewsTab } from "./interviews-tab";
import { FollowUps, SilenceIsNormal } from "./follow-ups";
import { type ListSettings, readLayout, readSettings } from "./list-settings";
import { ListFilters } from "./list-filters";
import { UnlinkedMoney } from "./unlinked-money";
import { SavedViews } from "./saved-views";
import { cacheApplication, reloadTracker } from "./stage-select";
import { type Tab, stagesIn } from "./stage-groups";

const applications = placeById("applications");
const UNDO_MS = 10_000;

// orval makes no infinite-query hook, so the generated listApplications and its key are used here.
function useApplicationPages(tab: Tab, settings: ListSettings, enabled: boolean) {
  // The board asks once for up to 100 and groups them here.
  const params = {
    stage: stagesIn(tab),
    limit: settings.layout === "board" ? 100 : 25,
    ...(settings.tag && { tag: settings.tag }),
    ...(settings.archived && { archived: true }),
    ...(settings.sort === "changed_asc" && { sort: settings.sort }),
  };
  return useInfiniteQuery({
    queryKey: [...getListApplicationsQueryKey(params), "pages"],
    queryFn: ({ pageParam, signal }) =>
      listApplications({ ...params, cursor: pageParam || undefined }, { signal }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
    enabled,
  });
}

type Moved = {
  id: string;
  from: ApplicationOut["stage"];
  to: ApplicationOut["stage"];
  version: number;
};

export function ApplicationsPage() {
  const me = useGetMe();
  const [url, setUrl] = useSearchParams();
  const settings = readSettings(url);
  const interviews = settings.tab === "interviews";
  const tab: Tab = settings.tab === "closed" ? "closed" : "active";
  const view = readLayout(url);
  const withContracts = url.get("contract") === "1";
  const wide = useWideScreen();
  const followUps = useListFollowUps({ query: { enabled: !interviews && view === "list" } });
  const [now] = useState(() => new Date());
  const pages = useApplicationPages(tab, settings, !interviews);
  const queryClient = useQueryClient();
  const [selection, setSelection] = useState<ReadonlySet<string>>(new Set());

  const [moved, setMoved] = useState<Moved | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const undo = useUpdateApplication({
    request: { headers: { "If-Match": `"${moved?.version}"` } },
    mutation: {
      // The toast keeps its version until the undo is done; on an error it stays, so Undo can be tried again.
      onSuccess: (updated) => {
        setMoved(null);
        cacheApplication(queryClient, updated);
      },
      onError: () => restartHideTimer(),
      onSettled: (_data, _error, { applicationId }) => reloadTracker(queryClient, applicationId),
    },
  });

  function restartHideTimer() {
    clearTimeout(hideTimer.current);
    hideTimer.current = setTimeout(() => setMoved(null), UNDO_MS);
  }

  function showMoved(updated: ApplicationOut, from: ApplicationOut["stage"]) {
    setMoved({ id: updated.id, from, to: updated.stage, version: updated.version });
    undo.reset();
    restartHideTimer();
  }

  // The default value leaves the URL, so the plain /applications link stays the same page.
  function choose(key: string, value: string, fallback: string) {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (value === fallback) next.delete(key);
      else next.set(key, value);
      // Another tab shows other applications, so the open one closes.
      if (key === "tab") next.delete("open");
      return next;
    });
  }

  const items = pages.data?.pages.flatMap((page) => page.items) ?? [];
  const openId = interviews ? null : url.get("open");
  // ?open=<id> keeps the open item in the address, so Back closes it.
  function hrefFor(id: string | null): string {
    const next = new URLSearchParams(url);
    if (id === null) next.delete("open");
    else next.set("open", id);
    const query = next.toString();
    return query ? `?${query}` : "?";
  }
  const markFailed = useApplicationKeys(items, showMoved);
  const showContracts = withContracts && view === "table" && !interviews;
  const contracts = useApplicationContracts(
    items.map((application) => application.id),
    showContracts,
  );

  if (me.data && !me.data.flags.tracker) {
    return (
      <PageHeader
        title={applications.label}
        purpose="Applications is not turned on for your account yet."
      />
    );
  }

  const views = { onMoved: showMoved, items, openHref: hrefFor };
  const selected = items.filter((item) => selection.has(item.id));
  const importLink = (
    <Link
      to="/applications/import"
      className="inline-flex min-h-11 items-center font-medium text-primary underline"
    >
      Import from a spreadsheet
    </Link>
  );
  const filters = !interviews && (
    <ListFilters key={settings.tag} settings={settings} choose={choose} table={view === "table"} />
  );
  const followUpsPanel = !interviews && tab === "active" && <FollowUps onMoved={showMoved} />;
  const silence = !interviews &&
    items.some((a) => a.stage === "rejected" || a.stage === "ghosted") && (
      <div className="mb-4">
        <SilenceIsNormal />
      </div>
    );

  return (
    <>
      {/* A phone already names the page in the bottom bar; the heading stays for screen readers. */}
      <div className={wide ? undefined : "sr-only"}>
        <PageHeader title={applications.label} purpose={applications.purpose} />
      </div>
      {wide && <SavedViews />}
      {/* On a phone the choices are one row that scrolls sideways; py-1 keeps focus rings. */}
      <div
        hidden={Boolean(openId) && !wide}
        className="mb-2 flex items-center gap-4 overflow-x-auto py-1 *:shrink-0 lg:mb-4 lg:flex-wrap lg:overflow-visible"
      >
        <fieldset className="flex gap-1.5">
          <legend className="sr-only">Show</legend>
          <Chip
            kind="choice"
            selected={!interviews && tab === "active"}
            onClick={() => choose("tab", "active", "active")}
          >
            Active
          </Chip>
          <Chip
            kind="choice"
            selected={interviews}
            onClick={() => choose("tab", "interviews", "active")}
          >
            Interviews
          </Chip>
          <Chip
            kind="choice"
            selected={!interviews && tab === "closed"}
            onClick={() => choose("tab", "closed", "active")}
          >
            Closed
          </Chip>
        </fieldset>
        <fieldset hidden={interviews} className="ml-auto flex gap-1.5">
          <legend className="sr-only">View</legend>
          <Chip
            kind="choice"
            selected={view === "list"}
            onClick={() => choose("view", "list", "list")}
          >
            List
          </Chip>
          <Chip
            kind="choice"
            selected={view === "table"}
            onClick={() => choose("view", "table", "list")}
          >
            Table
          </Chip>
          <Chip
            kind="choice"
            selected={view === "board"}
            onClick={() => choose("view", "board", "list")}
          >
            Board
          </Chip>
          {view === "table" && (
            <Chip
              selected={withContracts}
              onClick={() => choose("contract", withContracts ? "" : "1", "")}
            >
              Contract details
            </Chip>
          )}
        </fieldset>
        {wide && importLink}
      </div>
      {openId ? null : wide ? (
        filters
      ) : (
        // Research/10: the first row starts high up on a phone, so the rest folds into one "More".
        <details className="mb-2">
          <summary className="min-h-11 cursor-pointer content-center font-medium text-primary">
            Filters and more
          </summary>
          <div className="mt-2 flex flex-col gap-3">
            <SavedViews />
            {importLink}
            {filters}
            {followUpsPanel}
            {silence}
          </div>
        </details>
      )}
      {!interviews && !openId && view === "table" && (
        <BulkBar
          selected={selected}
          archived={settings.archived}
          onClear={() => setSelection(new Set())}
        />
      )}
      <output className="block">
        {moved && !undo.isPending && (
          <span className="inline-flex items-center gap-3 rounded-full border border-line bg-surface px-4 py-2 text-ink">
            Moved to {STAGE_LABELS[moved.to]}
            <button
              type="button"
              className="font-semibold underline"
              onClick={() => undo.mutate({ applicationId: moved.id, data: { stage: moved.from } })}
            >
              Undo
            </button>
            {undo.isError && <span>Couldn't undo. Try again.</span>}
          </span>
        )}
      </output>
      {markFailed && (
        <p role="alert" className="text-danger">
          Could not change the stage. Try again.
        </p>
      )}
      {wide && !openId && followUpsPanel}
      {wide && !openId && silence}
      {openId && !pages.isPending ? (
        // The owner's one detail pattern: the list slides narrow, the item fills the right.
        wide ? (
          <div className="grid grid-cols-[22rem_minmax(0,1fr)] items-start gap-6">
            <NarrowList items={items} openId={openId} hrefFor={hrefFor} />
            <ApplicationDetail
              id={openId}
              items={items}
              hrefFor={hrefFor}
              wide
              onMoved={showMoved}
            />
          </div>
        ) : (
          <ApplicationDetail
            id={openId}
            items={items}
            hrefFor={hrefFor}
            wide={false}
            onMoved={showMoved}
          />
        )
      ) : interviews ? (
        <InterviewsTab />
      ) : pages.isPending ? (
        <div
          aria-hidden="true"
          className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
        />
      ) : isForbidden(pages.error) ? (
        <NoAccess />
      ) : pages.isError ? (
        <div role="alert" className="flex flex-col items-start gap-2 py-6">
          <p>Applications could not be loaded.</p>
          <SecondaryButton onClick={() => void pages.refetch()}>Try again</SecondaryButton>
        </div>
      ) : items.length === 0 ? (
        settings.tag || settings.archived ? (
          <p className="py-6">Nothing matches these filters.</p>
        ) : tab === "active" ? (
          <div className="flex flex-col items-start gap-2 py-6">
            <p>No applications yet. Save a job in Jobs and it shows up here.</p>
            <Link to="/jobs" className="font-medium text-primary underline">
              Find jobs
            </Link>
          </div>
        ) : (
          <p className="py-6">Nothing closed yet.</p>
        )
      ) : view === "board" ? (
        <ApplicationsBoard {...views} stages={stagesIn(tab)} />
      ) : view === "list" ? (
        <ApplicationsList
          {...views}
          followUps={followUps.data?.items ?? []}
          // On a phone the panel is folded into "Filters and more", so the row keeps its full line.
          panelShown={!!followUpsPanel && wide && !openId}
          now={now}
        />
      ) : (
        <ApplicationsTable
          {...views}
          columns={settings.columns}
          selection={selection}
          onSelect={setSelection}
          contracts={showContracts ? contracts : undefined}
        />
      )}
      {!interviews && !openId && pages.hasNextPage && (
        <div className="mt-4">
          <SecondaryButton
            busy={pages.isFetchingNextPage}
            onClick={() => void pages.fetchNextPage()}
          >
            Show more
          </SecondaryButton>
        </div>
      )}
      {!interviews && !openId && <UnlinkedMoney />}
    </>
  );
}
