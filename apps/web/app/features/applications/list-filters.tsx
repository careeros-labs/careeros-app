import { useState } from "react";

import { Chip } from "../../components/chip";
import { COLUMNS, COLUMN_LABELS, type ListSettings } from "./list-settings";

type ListFiltersProps = {
  settings: ListSettings;
  choose: (key: string, value: string, fallback: string) => void;
  /** Columns change only the table. */
  table: boolean;
};

const field = "min-h-11 rounded-full border border-line-strong bg-surface px-3 text-body";

/** Tag, archived, sort and columns. Each lives in the address, so a saved view can bring it back. */
export function ListFilters({ settings, choose, table }: ListFiltersProps) {
  const [tag, setTag] = useState(settings.tag ?? "");
  return (
    <div className="mb-4 flex flex-wrap items-end gap-4">
      <form
        className="flex items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          choose("tag", tag.trim().toLowerCase(), "");
        }}
      >
        <label className="flex flex-col text-small">
          Only the tag
          <input
            value={tag}
            maxLength={40}
            onChange={(event) => setTag(event.target.value)}
            className={field}
          />
        </label>
        <button type="submit" className="min-h-11 font-medium underline">
          Filter
        </button>
      </form>
      {settings.tag && (
        <Chip
          selected
          onClick={() => {
            setTag("");
            choose("tag", "", "");
          }}
        >
          <span className="sr-only">Remove the filter: tag</span> {settings.tag}
        </Chip>
      )}
      <Chip
        selected={settings.archived}
        onClick={() => choose("archived", settings.archived ? "" : "1", "")}
      >
        Archived
      </Chip>
      <label className="flex flex-col text-small">
        Order
        <select
          value={settings.sort}
          onChange={(event) => choose("sort", event.target.value, "changed_desc")}
          className={field}
        >
          <option value="changed_desc">Newest change first</option>
          <option value="changed_asc">Oldest change first</option>
        </select>
      </label>
      <fieldset hidden={!table} className="flex flex-wrap items-center gap-3 text-small">
        <legend className="mb-1">Columns</legend>
        {COLUMNS.map((column) => (
          <label key={column} className="flex min-h-6 items-center gap-1.5">
            <input
              type="checkbox"
              checked={settings.columns.includes(column)}
              onChange={(event) => {
                const next = COLUMNS.filter((c) =>
                  c === column ? event.target.checked : settings.columns.includes(c),
                );
                choose("cols", next.join(","), COLUMNS.join(","));
              }}
            />
            {COLUMN_LABELS[column]}
          </label>
        ))}
      </fieldset>
    </div>
  );
}
