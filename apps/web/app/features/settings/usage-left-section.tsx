import { useGetUsageLeftToday, type UsageLeftItem } from "@careeros/api-client";

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

// "Tailorings: 3 of 5 left" (CO-UX-06). Counts and dates only.
function line(item: UsageLeftItem): string {
  return `${item.label}: ${Math.max(item.limit - item.used, 0)} of ${item.limit} left`;
}

/** Every free daily limit and how much of it is left today. */
export function UsageLeftSection() {
  const usage = useGetUsageLeftToday();
  let body;
  if (usage.isPending) body = <p className="text-muted">Loading…</p>;
  else if (usage.isError) {
    body = (
      <p role="alert">
        Usage could not be loaded.{" "}
        <button type="button" onClick={() => void usage.refetch()} className="underline">
          Try again
        </button>
      </p>
    );
  } else {
    const items = usage.data.items;
    body = (
      <>
        <ul className="flex flex-col gap-1">
          {items.map((item) => (
            <li key={item.key}>{line(item)}</li>
          ))}
        </ul>
        {items[0] && (
          <p className="text-muted">More from {when.format(new Date(items[0].resets_at))}.</p>
        )}
      </>
    );
  }
  return (
    <section aria-labelledby="usage-left-heading" className="flex flex-col items-start gap-2">
      <h2 id="usage-left-heading" className="text-h2 font-semibold">
        Usage left today
      </h2>
      <p className="text-muted">
        These limits keep the free service running for everyone. Each starts again at the end of
        your day (set your time zone above).
      </p>
      {body}
    </section>
  );
}
