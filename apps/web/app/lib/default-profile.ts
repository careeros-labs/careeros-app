import { useGetPreferences, useListProfiles } from "@careeros/api-client";

/** The user's default profile (or the first one) and its preferences; profile is undefined when there is none. */
export function useDefaultProfile() {
  const profiles = useListProfiles();
  const profile = profiles.data?.find((p) => p.is_default) ?? profiles.data?.[0];
  const preferences = useGetPreferences(profile?.id ?? "", { query: { enabled: !!profile } });
  return { profiles, profile, preferences };
}
