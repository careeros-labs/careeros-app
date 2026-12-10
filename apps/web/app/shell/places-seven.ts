import { PLACES, type Place } from "./places";

// The seven places of a person, then Settings at the bottom: the sidebar, the tab bar and the More page read this list.
const IDS = ["today", "jobs", "applications", "inbox", "network", "money", "me", "settings"];

export const SEVEN_PLACES: readonly Place[] = IDS.map((id) => {
  const place = PLACES.find((p) => p.id === id);
  if (!place) throw new Error(`No place with id ${id}`);
  return place;
});

// Pages that moved under a place keep their own URL, and that place stays current on them.
export const ALSO_UNDER: Record<string, readonly string[]> = {
  jobs: ["/saved-searches"],
  network: ["/events"],
  settings: ["/autopilot"],
};
