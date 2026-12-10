import { useGetRulesFreshness } from "@careeros/api-client";

/** A rules list about work status, permits or pay last checked over 90 days ago gets a box. A list
 * with no date at all is only a quiet line: it is not "old", nobody has dated it yet. */
export function RulesBanner() {
  const rules = useGetRulesFreshness();
  if (!rules.data) return null;
  const stale = rules.data.files.filter((f) => f.state === "stale");
  const undated = rules.data.files.filter((f) => f.state === "not_checked");
  if (!stale.length && !undated.length) return null;
  return (
    <>
      {stale.length > 0 && (
        <aside className="mb-4 rounded-2xl border border-line p-3 text-small">
          <p className="font-medium">These rules may have changed.</p>
          <ul className="list-disc pl-5">
            {stale.map((f) => (
              <li key={f.key}>
                {f.name}: last checked {f.last_checked} ({f.age_days} days ago)
              </li>
            ))}
          </ul>
          <p className="text-muted">{rules.data.note}</p>
        </aside>
      )}
      {undated.length > 0 && (
        <p className="mb-4 text-small text-muted">
          Rule lists not checked yet: {undated.map((f) => f.name).join("; ")}.
        </p>
      )}
    </>
  );
}
