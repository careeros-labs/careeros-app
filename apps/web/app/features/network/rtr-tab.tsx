import {
  ListRtrsStatus,
  getExportRtrsUrl,
  getListRtrsQueryKey,
  listRtrs,
} from "@careeros/api-client";
import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { useSearchParams } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { Chip } from "../../components/chip";
import { useFocusLater } from "../../lib/focus-later";
import { NoAccess, isForbidden } from "../../lib/no-access";
import { useDebouncedText } from "../../lib/use-debounced-text";
import { RtrCard } from "./rtr-card";
import { RtrForm } from "./rtr-form";
import { RTR_MEANING, STATUS_LABELS } from "./words";

type Status = keyof typeof ListRtrsStatus;
const STATUSES = Object.values(ListRtrsStatus);

function TextFilter({ name, label }: { name: string; label: string }) {
  const id = useId();
  const [url, setUrl] = useSearchParams();
  const { text, type, commitNow } = useDebouncedText(url.get(name) ?? "", (value) =>
    setUrl(
      (current) => {
        const next = new URLSearchParams(current);
        if (value.trim()) next.set(name, value.trim());
        else next.delete(name);
        return next;
      },
      { replace: true },
    ),
  );
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-small font-medium">
        {label}
      </label>
      <input
        id={id}
        type="search"
        value={text}
        onChange={(e) => type(e.target.value)}
        onBlur={commitNow}
        className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
      />
    </div>
  );
}

// orval makes no infinite-query hook, so the generated listRtrs and its key are used here.
function useRtrPages(params: { status?: Status; vendor?: string; end_client?: string }) {
  return useInfiniteQuery({
    queryKey: [...getListRtrsQueryKey(params), "pages"],
    queryFn: ({ pageParam, signal }) =>
      listRtrs({ ...params, cursor: pageParam || undefined }, { signal }),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    placeholderData: keepPreviousData,
  });
}

/** The RTR ledger: every RTR, filters in the URL, log a new one, download them all. */
export function RtrTab() {
  const [url, setUrl] = useSearchParams();
  const [logging, setLogging] = useState(false);
  const back = useFocusLater();
  const status = STATUSES.find((s) => s === url.get("status"));
  const vendor = url.get("vendor") || undefined;
  const client = url.get("client") || undefined;
  const pages = useRtrPages({ status, vendor, end_client: client });
  const items = pages.data?.pages.flatMap((page) => page.items) ?? [];
  const filtered = Boolean(status || vendor || client);

  function chooseStatus(value: Status | undefined) {
    setUrl((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set("status", value);
      else next.delete("status");
      return next;
    });
  }

  let list;
  if (pages.isPending) {
    list = (
      <div
        aria-hidden="true"
        className="h-40 rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
      />
    );
  } else if (isForbidden(pages.error)) list = <NoAccess />;
  else if (pages.isError) {
    list = (
      <div role="alert" className="flex flex-col items-start gap-2 py-6">
        <p>RTRs could not be loaded.</p>
        <SecondaryButton onClick={() => void pages.refetch()}>Try again</SecondaryButton>
      </div>
    );
  } else if (items.length === 0) {
    list = (
      <p className="py-6">
        {filtered
          ? "No RTRs match these filters."
          : "No RTRs yet. When a vendor asks for your RTR, log it here before you sign."}
      </p>
    );
  } else {
    list = (
      <div className="flex flex-col gap-3">
        {items.map((rtr) => (
          <RtrCard key={rtr.id} rtr={rtr} />
        ))}
        {pages.hasNextPage && (
          <div>
            <SecondaryButton
              busy={pages.isFetchingNextPage}
              onClick={() => void pages.fetchNextPage()}
            >
              Show more
            </SecondaryButton>
          </div>
        )}
      </div>
    );
  }

  return (
    <section aria-labelledby="rtr-heading" className="flex flex-col gap-4">
      <h2 id="rtr-heading" className="sr-only">
        RTRs
      </h2>
      <p className="text-muted">{RTR_MEANING}</p>
      <div className="flex flex-wrap items-center gap-3">
        {!logging && (
          <PrimaryButton ref={back.ref} onClick={() => setLogging(true)}>
            Log an RTR
          </PrimaryButton>
        )}
        {/* A plain link: the browser saves the CSV file; the generated client would read it as JSON. */}
        <a href={getExportRtrsUrl()} download className="font-medium text-primary underline">
          Download RTR list (CSV)
        </a>
      </div>
      {logging && (
        <RtrForm
          onDone={() => {
            back.soon();
            setLogging(false);
          }}
        />
      )}
      <div className="flex flex-wrap items-end gap-3">
        <fieldset className="flex flex-wrap gap-1.5">
          <legend className="sr-only">Status</legend>
          <Chip kind="choice" selected={!status} onClick={() => chooseStatus(undefined)}>
            All
          </Chip>
          {STATUSES.map((s) => (
            <Chip kind="choice" key={s} selected={status === s} onClick={() => chooseStatus(s)}>
              {STATUS_LABELS[s]}
            </Chip>
          ))}
        </fieldset>
        <TextFilter name="vendor" label="Filter by vendor" />
        <TextFilter name="client" label="Filter by end client" />
      </div>
      {list}
    </section>
  );
}
