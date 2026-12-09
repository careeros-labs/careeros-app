const TIPS: [example: string, words: string][] = [
  ['"data engineer"', "these words together, in this order"],
  ["python OR golang", "either word (OR in capitals)"],
  ["-senior", "leave out jobs with this word"],
  ["company:acme  title:lead  skill:kubernetes", "look in one place only"],
  ['company:"Example Bank"', "quotes keep a name with spaces together"],
];

/** How to write a search, shown under the Jobs search box. */
export function SearchTips() {
  return (
    <details aria-label="Search tips" className="text-small">
      <summary className="min-h-6 w-fit cursor-pointer font-medium text-primary">
        Search tips
      </summary>
      <div className="mt-2 flex flex-col gap-2 rounded-card bg-soft p-4">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {TIPS.map(([example, words]) => (
            <div key={example} className="contents">
              <dt>
                <code>{example}</code>
              </dt>
              <dd>{words}</dd>
            </div>
          ))}
        </dl>
        <p>
          Plain words alone, like data engineer, are matched as one phrase. Once you use any of the
          above, each word can be anywhere in the job.
        </p>
      </div>
    </details>
  );
}
