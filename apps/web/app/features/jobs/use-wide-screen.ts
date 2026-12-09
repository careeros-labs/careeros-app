import { useSyncExternalStore } from "react";

// Wide enough for the list and the job side by side; narrower screens open a job as its own page.
const WIDE = "(min-width: 1280px)";

function subscribe(onChange: () => void) {
  const media = window.matchMedia(WIDE);
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

export function useWideScreen(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(WIDE).matches,
    () => true,
  );
}
