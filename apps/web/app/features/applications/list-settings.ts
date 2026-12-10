import { ViewSettingsColumnsItem, ViewSettingsSort, type ViewSettings } from "@careeros/api-client";

export type Column = ViewSettingsColumnsItem;
export type ListSettings = Required<ViewSettings>;

export const COLUMNS = Object.values(ViewSettingsColumnsItem);
export const COLUMN_LABELS: Record<Column, string> = {
  company: "Company",
  stage: "Stage",
  changed: "Changed",
  interviews: "Interviews",
  tags: "Tags",
};

/** What the Applications URL shows. A value left out of the URL means its default. */
export function readSettings(url: URLSearchParams): ListSettings {
  const tab = url.get("tab");
  const cols = url.get("cols");
  return {
    tab: tab === "closed" || tab === "interviews" ? tab : "active",
    layout: url.get("view") === "board" ? "board" : "table",
    tag: url.get("tag") || null,
    archived: url.get("archived") === "1",
    sort: url.get("sort") === "changed_asc" ? ViewSettingsSort.changed_asc : "changed_desc",
    columns: cols === null ? COLUMNS : COLUMNS.filter((c) => cols.split(",").includes(c)),
  };
}

/** The URL for these settings; defaults stay out, so the plain /applications link is the default view. */
export function settingsToUrl(settings: ViewSettings): URLSearchParams {
  const url = new URLSearchParams();
  if (settings.tab && settings.tab !== "active") url.set("tab", settings.tab);
  if (settings.layout === "board") url.set("view", "board");
  if (settings.tag) url.set("tag", settings.tag);
  if (settings.archived) url.set("archived", "1");
  if (settings.sort === "changed_asc") url.set("sort", "changed_asc");
  if (settings.columns && settings.columns.length < COLUMNS.length)
    url.set("cols", settings.columns.join(","));
  return url;
}
