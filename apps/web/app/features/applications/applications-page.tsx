import {
  type ApplicationOut,
  getListApplicationsQueryKey,
  listApplications,
  useGetMe,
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
import { placeById } from "../../shell/places";
import { ApplicationsBoard, ApplicationsTable } from "./application-views";
import { InterviewsTab } from "./interviews-tab";
import { FollowUps, SilenceIsNormal } from "./follow-ups";
import { cacheApplication, reloadTracker } from "./stage-select";
import { type Tab, stagesIn } from "./stage-groups";

const applications = placeById("applications");
const UNDO_MS = 10_000;

// orval makes no infinite-query hook, so the generated listApplications and its key are used here.
function useApplicationPages(tab: Tab, view: "table" | "board", enabled: boolean) {
  // The board asks once for up to 100 and groups them here.
  const params = { stage: stagesIn(tab), limit: view === "board" ? 100 : 25 };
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
  const interviews = url.get("tab") === "interviews";
  const tab: Tab = url.get("tab") === "closed" ? "closed" : "active";
  const view = url.get("view") === "board" ? "board" : "table";
  const pages = useApplicationPages(tab, view, !interviews);
  const queryClient = useQueryClient();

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
  function choose(key: "tab" | "view", value: string, fallback: string) {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (value === fallback) next.delete(key);
      else next.set(key, value);
      return next;
    });
  }

  if (me.data && !me.data.flags.tracker) {
    return (
      <PageHeader
        title={applications.label}
        purpose="Applications is not turned on for your account yet."
      />
    );
  }

  const items = pages.data?.pages.flatMap((page) => page.items) ?? [];
  const views = { onMoved: showMoved, items };

  return (
    <>
      <PageHeader title={applications.label} purpose={applications.purpose} />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <fieldset className="flex gap-1.5">
          <legend className="sr-only">Show</legend>
          <Chip
            selected={!interviews && tab === "active"}
            onClick={() => choose("tab", "active", "active")}
          >
            Active
          </Chip>
          <Chip selected={interviews} onClick={() => choose("tab", "interviews", "active")}>
            Interviews
          </Chip>
          <Chip
            selected={!interviews && tab === "closed"}
            onClick={() => choose("tab", "closed", "active")}
          >
            Closed
          </Chip>
        </fieldset>
        <fieldset hidden={interviews} className="ml-auto flex gap-1.5">
          <legend className="sr-only">View</legend>
          <Chip selected={view === "table"} onClick={() => choose("view", "table", "table")}>
            Table
          </Chip>
          <Chip selected={view === "board"} onClick={() => choose("view", "board", "table")}>
            Board
          </Chip>
        </fieldset>
        <Link to="/applications/import" className="font-medium text-primary underline">
          Import from a spreadsheet
        </Link>
      </div>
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
      {!interviews && tab === "active" && <FollowUps onMoved={showMoved} />}
      {!interviews && items.some((a) => a.stage === "rejected" || a.stage === "ghosted") && (
        <div className="mb-4">
          <SilenceIsNormal />
        </div>
      )}
      {interviews ? (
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
        tab === "active" ? (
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
      ) : (
        <ApplicationsTable {...views} />
      )}
      {!interviews && pages.hasNextPage && (
        <div className="mt-4">
          <SecondaryButton
            busy={pages.isFetchingNextPage}
            onClick={() => void pages.fetchNextPage()}
          >
            Show more
          </SecondaryButton>
        </div>
      )}
    </>
  );
}
