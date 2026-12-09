import {
  getGetPreferencesQueryKey,
  getListProfilesQueryKey,
  getSearchJobsQueryKey,
  useCreateProfile,
  usePutPreferences,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";

import { type Draft, checkDraft, fieldErrors, toInput } from "./preferences";

export type SaveResult = { ok: boolean; errors: Record<string, string>; message: string };

/** Saves a draft; the first save also makes the user's first profile. Errors come back keyed by field. */
export function useSavePreferences(profileId: string | undefined) {
  const queryClient = useQueryClient();
  const createProfile = useCreateProfile();
  const put = usePutPreferences();

  async function save(draft: Draft): Promise<SaveResult> {
    const found = checkDraft(draft);
    if (Object.keys(found).length > 0) {
      return {
        ok: false,
        errors: found,
        message: "Some answers need a fix. See the notes below each one.",
      };
    }
    const data = toInput(draft);
    try {
      const id =
        profileId ?? (await createProfile.mutateAsync({ data: { name: "My profile" } })).id;
      const saved = await put.mutateAsync({ profileId: id, data });
      // Cached first, so a new profile's form is not swapped for a loading state.
      queryClient.setQueryData(getGetPreferencesQueryKey(id), saved);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: getListProfilesQueryKey() }),
        // Fit depends on these preferences.
        queryClient.invalidateQueries({ queryKey: getSearchJobsQueryKey() }),
      ]);
      return { ok: true, errors: {}, message: "Saved. Jobs now show how well they fit you." };
    } catch (error) {
      const errors = fieldErrors(error, data);
      const message =
        Object.keys(errors).length > 0
          ? "Some answers need a fix. See the notes below each one."
          : "Could not save. Try again.";
      return { ok: false, errors, message };
    }
  }

  return { save, saving: createProfile.isPending || put.isPending };
}
