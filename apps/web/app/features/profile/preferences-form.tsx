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
  WorkStatusField,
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

  async function submit(sent: Draft, done?: string) {
    setStatus("");
    const result = await save(sent);
    setErrors(result.errors);
    setStatus(result.ok && done ? done : result.message);
  }

  function removeStatus() {
    const sent = { ...draft, work_status: null, work_status_consent: false };
    setDraft(sent);
    void submit(sent, "Your work status is removed, and its saved history is deleted.");
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit(draft);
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
      <WorkStatusField {...fields} onRemove={removeStatus} />
      <div className="flex flex-wrap items-center gap-3">
        <PrimaryButton type="submit" disabled={saving}>
          {saving ? "Saving…" : "Save preferences"}
        </PrimaryButton>
        <output>{status}</output>
      </div>
    </form>
  );
}
