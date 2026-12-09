import type { PreferencesOutput } from "@careeros/api-client";
import { Link } from "react-router";

import type { BlockStatus } from "../../lib/block-status";
import { useDefaultProfile } from "../../lib/default-profile";

// Work status alone does not make a search: only the workplace and the lists count.
function isEmpty(p: PreferencesOutput): boolean {
  const lists = [p.titles, p.places, p.employment_types, p.tax_terms, p.rate_floors, p.skills];
  return !p.workplace && lists.every((list) => !list?.length);
}

/** "ready" when the user still has to set up a profile or preferences. */
export function useSetupStatus(): { status: BlockStatus; retry: () => void } {
  const { profiles, profile, preferences } = useDefaultProfile();
  const retry = () => void (profiles.isError ? profiles.refetch() : preferences.refetch());
  if (profiles.isError || (profile && preferences.isError)) return { status: "error", retry };
  if (profiles.isPending || (profile && preferences.isPending)) return { status: "loading", retry };
  const needed = !profile || !preferences.data || isEmpty(preferences.data);
  return { status: needed ? "ready" : "empty", retry };
}

export function SetupBlock() {
  const { status, retry } = useSetupStatus();
  if (status === "empty" || status === "loading") return null;
  return (
    <section
      aria-labelledby="setup-heading"
      data-tone="mint"
      className="flex flex-col items-start gap-2 rounded-card border border-line bg-tone p-5"
    >
      <h2 id="setup-heading" className="text-h2 font-semibold">
        Finish setting up
      </h2>
      {status === "error" ? (
        <p role="alert">
          We could not check your profile.{" "}
          <button type="button" onClick={retry} className="font-medium underline">
            Try again
          </button>
        </p>
      ) : (
        <>
          <p>
            Tell us the jobs you want and your lowest pay, so we can show how well jobs fit you.
          </p>
          <Link to="/me" className="font-medium text-primary underline">
            Set your preferences
          </Link>
        </>
      )}
    </section>
  );
}
