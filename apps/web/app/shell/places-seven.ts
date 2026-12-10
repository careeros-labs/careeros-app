import { PLACES, type Place } from "./places";

// The seven places of a person, then Settings at the bottom. Not wired into the live sidebar yet:
// a screen opts in by reading this list instead of PLACES.
const IDS = ["today", "jobs", "applications", "inbox", "network", "money", "me", "settings"];

export const SEVEN_PLACES: readonly Place[] = IDS.map((id) => {
  const place = PLACES.find((p) => p.id === id);
  if (!place) throw new Error(`No place with id ${id}`);
  return place;
});
