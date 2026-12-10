import { Link, useSearchParams } from "react-router";

import { Checkbox } from "../../components/checkbox";
import { MAX_COMPARE, MIN_COMPARE, compareHref, readPicked, writePicked } from "./compare";

const KEY = "compare";

/** "Compare" on one job in the list; the picks live in the address. */
export function CompareToggle({ id, title }: { id: string; title: string }) {
  const [url, setUrl] = useSearchParams();
  const picked = readPicked(url, KEY);
  const on = picked.includes(id);
  const full = !on && picked.length >= MAX_COMPARE;
  if (full) return <span className="text-small text-muted">4 jobs picked to compare</span>;
  return (
    <div className="text-small">
      <Checkbox
        label={`Compare ${title}`}
        checked={on}
        onChange={(next) =>
          setUrl(
            (current) => {
              const now = readPicked(current, KEY);
              return writePicked(next ? [...now, id] : now.filter((p) => p !== id), current, KEY);
            },
            { replace: true },
          )
        }
      />
    </div>
  );
}

/** The bar under the filters once a job is picked: how many, and the link to compare them. */
export function CompareBar() {
  const [url, setUrl] = useSearchParams();
  const picked = readPicked(url, KEY);
  if (picked.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-card bg-soft px-4 py-2">
      <output>
        {picked.length} {picked.length === 1 ? "job" : "jobs"} picked to compare
        {picked.length < MIN_COMPARE && " · pick 1 more"}
      </output>
      {picked.length >= MIN_COMPARE && (
        <Link to={compareHref(picked)} className="font-medium text-primary underline">
          Compare side by side
        </Link>
      )}
      <button
        type="button"
        onClick={() => setUrl(writePicked([], url, KEY))}
        className="font-medium underline"
      >
        Clear picks
      </button>
    </div>
  );
}
