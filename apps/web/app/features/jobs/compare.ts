// Ported from careeros web/routes/explore.py (compare): 2 to 4 different jobs, picked in a list and
// kept in the address, so a comparison can be reloaded and shared.
export const MIN_COMPARE = 2;
export const MAX_COMPARE = 4;

/** The picked job ids from `?compare=a,b` (or `?ids=` on the compare page): unique, at most
 * `max` (4 to compare). */
export function readPicked(url: URLSearchParams, key: string, max = MAX_COMPARE): string[] {
  const ids = (url.get(key) ?? "").split(",").map((id) => id.trim());
  return [...new Set(ids.filter(Boolean))].slice(0, max);
}

/** The address with this list; an empty list leaves the address. */
export function writePicked(ids: string[], current: URLSearchParams, key: string): URLSearchParams {
  const url = new URLSearchParams(current);
  if (ids.length) url.set(key, ids.join(","));
  else url.delete(key);
  return url;
}

export function compareHref(ids: string[]): string {
  return `/jobs/compare?ids=${ids.map(encodeURIComponent).join(",")}`;
}
