import type { JobDetail, WatchIn, WatchOut } from "@careeros/api-client";

// Fictional watchlist for the mock API and the tests.
export function makeWatch(overrides: Partial<WatchOut> = {}): WatchOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000000w1",
    kind: "company",
    value: "Example Bank",
    created_at: "2026-12-09T15:00:00Z",
    ...overrides,
  };
}

/** Watches kept in memory, like the API: the same name again gives the one already there. */
export function watchesApi() {
  let watches: WatchOut[] = [];
  return {
    list: () => ({ items: watches }),
    add(body: WatchIn): [WatchOut, boolean] {
      const value = body.value.trim().split(/\s+/).join(" ");
      const found = watches.find(
        (w) => w.kind === body.kind && w.value.toLowerCase() === value.toLowerCase(),
      );
      if (found) return [found, false];
      const watch = makeWatch({ id: crypto.randomUUID(), kind: body.kind, value });
      watches = [...watches, watch];
      return [watch, true];
    },
    remove(id: string) {
      const before = watches.length;
      watches = watches.filter((w) => w.id !== id);
      return watches.length < before;
    },
    // shortcut: the mock looks at the company name and the title only; the API also reads the posting.
    watching(job: JobDetail): string[] {
      const company = (job.company?.name ?? job.company_as_given.value ?? "").toLowerCase();
      const title = job.title.toLowerCase();
      return watches
        .filter((w) =>
          w.kind === "company"
            ? company.includes(w.value.toLowerCase())
            : title.includes(w.value.toLowerCase()),
        )
        .map((w) => w.value);
    },
  };
}
