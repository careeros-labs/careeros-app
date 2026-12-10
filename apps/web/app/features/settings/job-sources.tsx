import { type SourceHealth, useGetMe, useListSources } from "@careeros/api-client";
import { CircleCheck, CirclePause, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { NoAccess, isForbidden } from "../../lib/no-access";
import { ScrollBox } from "../../components/scroll-box";
import { AddBoardForm, BoardActions } from "./source-admin";
import { SuggestedBoards } from "./suggested-boards";

const STATUS = {
  ok: { word: "OK", Icon: CircleCheck, tone: "text-ok" },
  failing: { word: "Failing", Icon: TriangleAlert, tone: "text-warn" },
  paused: { word: "Paused", Icon: CirclePause, tone: "text-muted" },
} as const satisfies Record<SourceHealth["status"], unknown>;

const readAt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

// Board id -> its last_checked_at when an admin clicked Check now.
type Checks = Record<string, string | null>;
type AdminTools = { checks: Checks; onChecked: (id: string, lastCheckedAt: string | null) => void };

function SourcesTable({ sources, admin }: { sources: SourceHealth[]; admin: AdminTools | null }) {
  return (
    // On a narrow screen the table scrolls inside its own box, never the whole page.
    <ScrollBox label="Every board">
      <table className="w-full text-left text-small">
        <thead className="text-muted">
          <tr>
            <th className="py-2 pr-3 font-medium">Company</th>
            <th className="py-2 pr-3 font-medium">Reader</th>
            <th className="py-2 pr-3 font-medium">Status</th>
            <th className="py-2 pr-3 font-medium">Last read</th>
            <th className="py-2 pr-3 font-medium">Jobs</th>
            <th className="py-2 pr-3 font-medium">Problem</th>
            <th className="py-2 pr-3 font-medium">Last checked</th>
            {admin && <th className="py-2 font-medium">Actions</th>}
          </tr>
        </thead>
        <tbody>
          {sources.map((source) => {
            const { word, Icon, tone } = STATUS[source.status];
            return (
              <tr key={source.id} className="border-t border-line">
                <td className="py-2 pr-3">
                  <bdi>{source.company}</bdi>
                </td>
                <td className="py-2 pr-3 capitalize">{source.reader}</td>
                <td className="py-2 pr-3">
                  <span className={`inline-flex items-center gap-1 font-medium ${tone}`}>
                    <Icon aria-hidden="true" size={16} />
                    {word}
                  </span>
                </td>
                <td className="py-2 pr-3">
                  {source.last_read_at ? readAt.format(new Date(source.last_read_at)) : "Never"}
                </td>
                <td className="py-2 pr-3">{source.jobs}</td>
                <td className="py-2 pr-3">{source.last_error}</td>
                <td className="py-2 pr-3">
                  {source.last_checked_at
                    ? readAt.format(new Date(source.last_checked_at))
                    : "Never"}
                </td>
                {admin && (
                  <td className="py-2">
                    <BoardActions
                      source={source}
                      checkedFrom={admin.checks[source.id]}
                      onChecked={admin.onChecked}
                    />
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollBox>
  );
}

/** The public job boards CareerOS reads, and how each is doing. Admins also get board tools. */
export function JobSourcesSection() {
  const isAdmin = useGetMe().data?.role === "admin";
  const [checks, setChecks] = useState<Checks>({});
  const waiting = (list: SourceHealth[] | undefined) =>
    list?.some((s) => s.id in checks && s.last_checked_at === checks[s.id]) ?? false;
  // While a check is waiting for its read, look again every 5 seconds.
  const sources = useListSources({
    query: { refetchInterval: (query) => (waiting(query.state.data) ? 5_000 : false) },
  });
  const admin = isAdmin
    ? { checks, onChecked: (id: string, at: string | null) => setChecks({ ...checks, [id]: at }) }
    : null;
  let body;
  if (sources.isPending) body = <p className="text-muted">Loading job sources…</p>;
  else if (isForbidden(sources.error)) body = <NoAccess />;
  else if (sources.isError) {
    body = (
      <p role="alert">
        Job sources could not be loaded.{" "}
        <button type="button" onClick={() => void sources.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else if (sources.data.length === 0) body = <p className="text-muted">No job boards yet.</p>;
  else {
    const count = (status: SourceHealth["status"]) =>
      sources.data.filter((s) => s.status === status).length;
    body = (
      <>
        <p>
          {sources.data.length} boards: {count("ok")} OK, {count("failing")} failing,{" "}
          {count("paused")} paused.
        </p>
        <details>
          <summary className="min-h-6 cursor-pointer font-medium text-primary underline">
            Show every board
          </summary>
          <SourcesTable sources={sources.data} admin={admin} />
        </details>
      </>
    );
  }
  return (
    <section aria-labelledby="sources-heading" className="flex flex-col gap-2">
      <h2 id="sources-heading" className="text-h2 font-semibold">
        Job sources
      </h2>
      <p className="text-muted">
        The public job boards we read for you. A failing board is tried again; after 6 failures in a
        row it is paused until the team fixes it.
      </p>
      {isAdmin && <AddBoardForm />}
      {isAdmin && <SuggestedBoards />}
      {body}
    </section>
  );
}
