import { useGetMe, useGetPreferences, useListProfiles } from "@careeros/api-client";

import { SecondaryButton } from "../../components/button";
import { PageHeader } from "../../shell/page-header";
import { placeById } from "../../shell/places";
import { PreferencesForm } from "./preferences-form";
import { EMPTY_PREFERENCES } from "./preferences";
import { ResumesSection } from "./resumes-section";

const me = placeById("me");

function Problem({ retry }: { retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 py-6">
      <p>Your profile could not be loaded.</p>
      <SecondaryButton onClick={retry}>Try again</SecondaryButton>
    </div>
  );
}

function Loading() {
  return (
    <div
      aria-hidden="true"
      className="h-60 max-w-3xl rounded-card bg-soft opacity-100 transition-opacity delay-300 starting:opacity-0"
    />
  );
}

export function ProfilePage() {
  const account = useGetMe();
  const profiles = useListProfiles();
  const profile = profiles.data?.find((p) => p.is_default) ?? profiles.data?.[0];
  const preferences = useGetPreferences(profile?.id ?? "", { query: { enabled: !!profile } });

  if (account.data && !account.data.flags.profile) {
    return <PageHeader title={me.label} purpose="Your profile is not turned on yet." />;
  }

  let body;
  if (profiles.isError) body = <Problem retry={() => void profiles.refetch()} />;
  else if (profile && preferences.isError)
    body = <Problem retry={() => void preferences.refetch()} />;
  else if (profiles.isPending || (profile && preferences.isPending)) body = <Loading />;
  else {
    body = (
      <PreferencesForm profileId={profile?.id} initial={preferences.data ?? EMPTY_PREFERENCES} />
    );
  }

  return (
    <>
      <PageHeader title={me.label} purpose={me.purpose} />
      <section aria-labelledby="preferences-heading" className="flex flex-col gap-4">
        <h2 id="preferences-heading" className="text-h2 font-semibold">
          What you are looking for
        </h2>
        {body}
      </section>
      <div className="mt-10">
        <ResumesSection />
      </div>
    </>
  );
}
