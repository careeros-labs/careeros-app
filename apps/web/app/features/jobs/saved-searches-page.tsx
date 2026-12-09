import {
  ApiError,
  type SavedSearchOut,
  type SavedSearchPatch,
  getListSavedSearchesQueryKey,
  useDeleteSavedSearch,
  useListSavedSearches,
  useUpdateSavedSearch,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type KeyboardEvent, useRef, useState } from "react";
import { Link } from "react-router";

import { PrimaryButton, SecondaryButton } from "../../components/button";
import { FREQUENCY_LABELS } from "../../lib/job-labels";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { describeFilters, writeFilters } from "./filters";
import { ALERT_CAP_REACHED } from "./save-search";
import { Skeleton } from "./skeleton";
import { Watchlist } from "./watchlist";

const place = placeById("saved-searches");

// Outside the component, so React calls it once when the button appears, not on every render.
const focusOnOpen = (button: HTMLButtonElement | null) => button?.focus();

const isGone = (error: unknown) => error instanceof ApiError && error.status === 404;

function problem(error: unknown): string {
  if (error instanceof ApiError && error.code === "alert_cap_reached") return ALERT_CAP_REACHED;
  return "That did not work. Try again.";
}

type RowProps = { search: SavedSearchOut; refresh: () => Promise<void>; onGone: () => void };

function SavedSearchRow({ search, refresh, onGone }: RowProps) {
  const [mode, setMode] = useState<"rename" | "delete" | null>(null);
  const [blankName, setBlankName] = useState(false);
  const deleteButton = useRef<HTMLButtonElement>(null);
  // Another tab or device may have deleted it; the list then drops the row.
  const onError = (error: unknown) => (isGone(error) ? onGone() : undefined);
  const update = useUpdateSavedSearch({
    mutation: {
      onSuccess: () => {
        setMode(null);
        return refresh();
      },
      onError,
    },
  });
  const remove = useDeleteSavedSearch({ mutation: { onSuccess: refresh, onError } });
  const failed = update.error ?? remove.error;
  const change = (data: SavedSearchPatch) => update.mutate({ searchId: search.id, data });
  const headingId = `saved-${search.id}`;
  const forThis = <span className="sr-only"> {search.name}</span>;

  function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("name")).trim();
    setBlankName(!name);
    if (name) change({ name });
  }

  function keepIt() {
    setMode(null);
    deleteButton.current?.focus();
  }

  const closeOnEscape = (event: KeyboardEvent) => event.key === "Escape" && keepIt();

  return (
    <li
      aria-labelledby={headingId}
      className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4"
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2 id={headingId} className="text-h2 font-semibold">
          <bdi>{search.name}</bdi>
        </h2>
        <Link
          to={`/jobs?${writeFilters(search.filters, new URLSearchParams())}`}
          className="ml-auto inline-flex min-h-11 items-center rounded-full bg-primary px-4 font-medium text-primary-ink md:min-h-9"
        >
          Open{forThis}
        </Link>
      </div>
      <p className="text-muted">
        <bdi>{describeFilters(search.filters)}</bdi>
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          role="switch"
          aria-checked={search.notify}
          disabled={update.isPending}
          onClick={() => change({ notify: !search.notify })}
          className="inline-flex min-h-11 items-center gap-2 rounded-full px-2 font-medium md:min-h-9"
        >
          <span
            aria-hidden="true"
            className={`h-5 w-9 rounded-full p-0.5 ${search.notify ? "bg-primary" : "bg-line-strong"}`}
          >
            <span
              className={`block size-4 rounded-full bg-surface ${search.notify ? "translate-x-4" : ""}`}
            />
          </span>
          Email alerts{forThis}
        </button>
        <span className="text-small text-muted">
          {search.notify ? FREQUENCY_LABELS[search.frequency] : "Off"}
        </span>
        <SecondaryButton aria-expanded={mode === "rename"} onClick={() => setMode("rename")}>
          Rename{forThis}
        </SecondaryButton>
        <SecondaryButton
          ref={deleteButton}
          aria-expanded={mode === "delete"}
          onClick={() => setMode("delete")}
        >
          Delete{forThis}
        </SecondaryButton>
      </div>
      {mode === "rename" && (
        <form onSubmit={rename} className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1">
            <span className="font-medium">New name</span>
            <input
              name="name"
              required
              maxLength={100}
              defaultValue={search.name}
              className="min-h-11 rounded-xl border border-line-strong bg-surface px-3"
            />
          </label>
          {blankName && <p role="alert">Type a name for this search.</p>}
          <PrimaryButton type="submit" disabled={update.isPending}>
            Save name
          </PrimaryButton>
          <SecondaryButton onClick={() => setMode(null)}>Cancel</SecondaryButton>
        </form>
      )}
      {mode === "delete" && (
        <div className="flex flex-wrap items-center gap-2">
          <p>Delete this saved search? Its alert emails stop too.</p>
          <PrimaryButton
            disabled={remove.isPending}
            onClick={() => remove.mutate({ searchId: search.id })}
            onKeyDown={closeOnEscape}
          >
            Yes, delete
          </PrimaryButton>
          {/* The safe choice gets the focus, so Enter never deletes by accident. */}
          <SecondaryButton ref={focusOnOpen} onClick={keepIt} onKeyDown={closeOnEscape}>
            Keep it
          </SecondaryButton>
        </div>
      )}
      {failed && !isGone(failed) ? <p role="alert">{problem(failed)}</p> : null}
    </li>
  );
}

export function SavedSearchesPage() {
  const queryClient = useQueryClient();
  const searches = useListSavedSearches();
  const [gone, setGone] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: getListSavedSearchesQueryKey() });
  return (
    <>
      <PageHeader title={place.label} purpose={place.purpose} />
      {gone && <output className="mb-4 block">This saved search was already removed.</output>}
      {searches.isPending ? (
        <Skeleton />
      ) : searches.isError ? (
        <p role="alert">
          Your saved searches could not be loaded.{" "}
          <button type="button" onClick={() => void searches.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : searches.data.length === 0 ? (
        <div className="flex flex-col items-start gap-3">
          <p>Save a search on the Jobs page to get new matches by email.</p>
          <Link to="/jobs" className="text-primary underline">
            Go to Jobs
          </Link>
        </div>
      ) : (
        <ul className="flex max-w-3xl flex-col gap-3">
          {searches.data.map((search) => (
            <SavedSearchRow
              key={search.id}
              search={search}
              refresh={refresh}
              onGone={() => {
                setGone(true);
                void refresh();
              }}
            />
          ))}
        </ul>
      )}
      <Watchlist />
    </>
  );
}
