import {
  ApiError,
  getListApplicationViewsQueryKey,
  useDeleteApplicationView,
  useListApplicationViews,
  useSaveApplicationView,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { SecondaryButton } from "../../components/button";
import { LoadError } from "../../lib/load-error";
import { readLayout, readSettings, settingsToUrl } from "./list-settings";

const field = "min-h-11 rounded-full border border-line-strong bg-surface px-3 text-body";

/** Pick a saved view (it sets the page's filters, sort and columns), save the current one, delete one. */
export function SavedViews() {
  const [url, setUrl] = useSearchParams();
  const queryClient = useQueryClient();
  const views = useListApplicationViews();
  const [name, setName] = useState("");
  const reload = () =>
    queryClient.invalidateQueries({ queryKey: getListApplicationViewsQueryKey() });
  const save = useSaveApplicationView({ mutation: { onSuccess: () => reload() } });
  const remove = useDeleteApplicationView({ mutation: { onSuccess: () => reload() } });

  // The view whose settings match the address is the one shown as chosen.
  const current = settingsToUrl(readSettings(url)).toString();
  // Saved views are tables or boards, so none of them is the list.
  const inList = readLayout(url) === "list";
  const chosen = inList
    ? undefined
    : views.data?.find((v) => settingsToUrl(v.settings).toString() === current);
  const cleanName = name.trim();

  let picker;
  if (views.isPending) picker = <p className="text-small text-muted">Loading saved views…</p>;
  else if (views.isError)
    picker = (
      <LoadError what="Saved views" error={views.error} onRetry={() => void views.refetch()} />
    );
  else if (views.data.length === 0)
    picker = <p className="text-small text-muted">No saved views yet. Save the one you see.</p>;
  else
    picker = (
      <>
        <label className="flex flex-col text-small">
          Saved view
          <select
            value={chosen?.id ?? ""}
            onChange={(event) => {
              const view = views.data.find((v) => v.id === event.target.value);
              if (view) setUrl(settingsToUrl(view.settings));
            }}
            className={field}
          >
            <option value="">{chosen ? "" : "Choose a view"}</option>
            {views.data.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
        {chosen && (
          <SecondaryButton
            disabled={remove.isPending}
            onClick={() => remove.mutate({ viewId: chosen.id })}
          >
            Delete “{chosen.name}”
          </SecondaryButton>
        )}
      </>
    );

  return (
    <section aria-label="Saved views" className="mb-4 flex flex-wrap items-end gap-3">
      {picker}
      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (cleanName)
            save.mutate(
              { data: { name: cleanName, settings: readSettings(url) } },
              { onSuccess: () => setName("") },
            );
        }}
      >
        <label className="flex flex-col text-small">
          Name for this view
          <input
            value={name}
            maxLength={60}
            onChange={(event) => setName(event.target.value)}
            className={field}
          />
        </label>
        <SecondaryButton type="submit" disabled={!cleanName || save.isPending}>
          Save view
        </SecondaryButton>
        {inList && (
          <span className="text-small text-muted">This view opens as a table for now</span>
        )}
      </form>
      {(save.isError || remove.isError) && (
        <p role="alert" className="basis-full text-small text-danger">
          {save.error instanceof ApiError && save.error.code === "view_cap_reached"
            ? "You have 30 saved views. Delete one first."
            : "Could not save the change. Try again."}
        </p>
      )}
    </section>
  );
}
