import type { PreferencesOutput } from "@careeros/api-client";
import { type ReactNode, useState } from "react";

import { PrimaryButton } from "../../components/button";
import {
  CONTRACT_JOB_TYPES,
  CompanyTypesField,
  IndustriesField,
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

/** Each part of the form is its own card; wide ones take the full row. */
function Part({ wide = false, children }: { wide?: boolean; children: ReactNode }) {
  return (
    <div
      className={`min-w-0 rounded-2xl border border-line bg-surface p-4 shadow-sm ${wide ? "xl:col-span-2" : ""}`}
    >
      {children}
    </div>
  );
}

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
      className="grid items-start gap-4 xl:grid-cols-2"
    >
      <Part>
        <TitlesField {...fields} />
      </Part>
      <Part>
        <PlacesField {...fields} />
      </Part>
      <Part>
        <WorkplaceField {...fields} />
      </Part>
      <Part>
        <JobTypesField {...fields} choices={CONTRACT_JOB_TYPES} />
      </Part>
      <Part>
        <TaxTermsField {...fields} />
      </Part>
      <Part>
        <IndustriesField {...fields} />
      </Part>
      <Part>
        <CompanyTypesField {...fields} />
      </Part>
      <Part>
        <RateFloorsField {...fields} />
      </Part>
      <Part wide>
        <SkillsField {...fields} />
      </Part>
      <Part wide>
        <WorkStatusField {...fields} onRemove={removeStatus} />
      </Part>
      <div className="flex flex-wrap items-center gap-3 xl:col-span-2">
        <PrimaryButton type="submit" busy={saving}>
          {saving ? "Saving…" : "Save preferences"}
        </PrimaryButton>
        <output>{status}</output>
      </div>
    </form>
  );
}
