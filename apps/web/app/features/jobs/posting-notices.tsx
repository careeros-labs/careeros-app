import type { PostingNoticesOut } from "@careeros/api-client";

/** What the posting itself says about the opening (Ontario 2026 job-posting rules). Shows only
 * the facts the posting states; "pipeline only" is left to the always-open warning (said once). */
export function PostingNotices({ notices }: { notices: PostingNoticesOut | null | undefined }) {
  if (!notices) return null;
  const rows: [string, string, string | null | undefined][] = [];
  if (notices.vacancy_status.value === "current")
    rows.push(["Opening", "A current vacancy", notices.vacancy_status.quote]);
  if (notices.expected_hire_by.value)
    rows.push(["Hire by", notices.expected_hire_by.value, notices.expected_hire_by.quote]);
  if (notices.ai_used_disclosed.value)
    rows.push(["AI screening", "The posting says AI is used", notices.ai_used_disclosed.quote]);
  if (notices.jurisdiction.value)
    rows.push(["Posting rules", notices.jurisdiction.value, notices.jurisdiction.quote]);
  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="posting-notices" className="rounded-card border border-line p-4">
      <h3 id="posting-notices" className="font-semibold">
        What the posting says
      </h3>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
        {rows.map(([label, value, quote]) => (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd>
              <bdi>{value}</bdi>
              {quote && (
                <q className="mt-0.5 block text-small text-muted">
                  <bdi>{quote}</bdi>
                </q>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
