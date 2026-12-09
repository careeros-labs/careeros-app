import type { SavedSearchOut } from "@careeros/api-client";

// Fictional saved searches for the mock API and the tests.
export function makeSavedSearch(overrides: Partial<SavedSearchOut> = {}): SavedSearchOut {
  return {
    id: "0193b0a0-0000-7000-8000-0000000005a1",
    name: "Remote Python C2C",
    filters: { q: "python", tax_terms: ["c2c"], workplace: ["remote"], employment_type: [] },
    frequency: "daily",
    notify: true,
    fast_lane: false,
    created_at: "2026-12-07T09:00:00Z",
    ...overrides,
  };
}
