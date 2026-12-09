import type { PreferencesOutput } from "@careeros/api-client";
import { useState } from "react";

import { PrimaryButton } from "../../components/button";
import {
  CONTRACT_JOB_TYPES,
  JobTypesField,
  PlacesField,
  RateFloorsField,
  SkillsField,
  TaxTermsField,
  TitlesField,
  WorkplaceField,
} from "./preference-fields";
import { type Draft, toDraft } from "./preferences";
import { useSavePreferences } from "./use-save-preferences";

type PreferencesFormProps = { profileId: string | undefined; initial: PreferencesOutput };

export function PreferencesForm({ profileId, initial }: PreferencesFormProps) {
  const [draft, setDraft] = useState(() => toDraft(initial));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [status, setStatus] = useState("");
  const { save, saving } = useSavePreferences(profileId);
  const fields = {
    draft,
    errors,
    onChange: (changed: Partial<Draft>) => setDraft((current) => ({ ...current, ...changed })),
  };

  async function submit() {
    setStatus("");
    const result = await save(draft);
    setErrors(result.errors);
    setStatus(result.message);
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="flex max-w-3xl flex-col gap-6"
    >
      <TitlesField {...fields} />
      <PlacesField {...fields} />
      <WorkplaceField {...fields} />
      <JobTypesField {...fields} choices={CONTRACT_JOB_TYPES} />
      <TaxTermsField {...fields} />
      <RateFloorsField {...fields} />
      <SkillsField {...fields} />
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save preferences"}
        </PrimaryButton>
        <output>{status}</output>
      </div>
    </form>
  );
}
