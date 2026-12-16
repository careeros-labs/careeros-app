import { type RouteConfig, index, layout, route } from "@react-router/dev/routes";

import { MORE, PLACES } from "./shell/places";

const placesWithAScreen = new Set([
  "today",
  "jobs",
  "saved-searches",
  "applications",
  "network",
  "inbox",
  "me",
  "settings",
  "autopilot",
]);

export default [
  // Component gallery with fake data; exists only on the dev server.
  ...(import.meta.env.DEV ? [route("dev/foundation", "routes/dev-foundation.tsx")] : []),
  route("sign-in", "routes/sign-in.tsx"),
  route("sign-in/link", "routes/sign-in-link.tsx"),
  route("terms", "routes/legal.tsx", { id: "terms" }),
  route("privacy", "routes/legal.tsx", { id: "privacy" }),
  route("privacy/contact", "routes/legal.tsx", { id: "privacy-contact" }),
  route("unsubscribe", "routes/unsubscribe.tsx"),
  route("accessibility", "routes/accessibility.tsx"),
  // Every app page sits inside this layout, which only lets signed-in users through.
  layout("routes/app-layout.tsx", [
    route("welcome", "routes/welcome.tsx"),
    // Outside the shell, so the printout holds only the resume.
    route("me/versions/:documentId/print", "routes/me-version-print.tsx"),
    route("network/rtr/:rtrId/proof", "routes/rtr-proof.tsx"),
    layout("routes/shell.tsx", [
      index("routes/today.tsx"),
      route("jobs", "routes/jobs.tsx"),
      route("jobs/compare", "routes/compare.tsx"),
      route("jobs/passed", "routes/passed-jobs.tsx"),
      route("jobs/before", "routes/before-posted.tsx"),
      route("jobs/paste", "routes/paste-job.tsx"),
      route("jobs/:jobId", "routes/job.tsx"),
      route("saved-searches", "routes/saved-searches.tsx"),
      route("applications", "routes/applications.tsx"),
      route("applications/import", "routes/import-applications.tsx"),
      route("network", "routes/network.tsx"),
      // Old Money addresses: they only redirect (to Applications).
      route("money", "routes/money.tsx"),
      route("money/contracts/:contractId", "routes/contract.tsx"),
      route("network/contacts", "routes/contacts.tsx"),
      route("network/contacts/:contactId", "routes/contact.tsx"),
      route("inbox", "routes/inbox.tsx"),
      route("me", "routes/me.tsx"),
      route("me/journal", "routes/journal.tsx"),
      route("me/status", "routes/me-status.tsx"),
      route("me/versions", "routes/me-versions.tsx"),
      route("evidence", "routes/evidence.tsx"),
      route("events", "routes/events.tsx"),
      route("settings", "routes/settings.tsx"),
      route("settings/boards", "routes/settings-boards.tsx"),
      route("settings/memory", "routes/settings-memory.tsx"),
      route("autopilot", "routes/autopilot.tsx"),
      // The other places share one placeholder page; the route id tells it which place to show.
      ...PLACES.filter((place) => !placesWithAScreen.has(place.id)).map((place) =>
        route(place.path, "routes/place.tsx", { id: place.id }),
      ),
      route(MORE.path, "routes/more.tsx"),
      route("*", "routes/not-found.tsx"),
    ]),
  ]),
] satisfies RouteConfig;
