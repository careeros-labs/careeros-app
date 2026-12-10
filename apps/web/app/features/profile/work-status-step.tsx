import type { StatusClock } from "@careeros/api-client";

import { Checkbox } from "../../components/checkbox";
import { WorkStatusField } from "./preference-fields";
import type { Draft } from "./preferences";

/** The permit date the status page also asks for, by work status. */
export const DATE_FOR: Partial<
  Record<NonNullable<Draft["work_status"]>, [StatusClock["kind"], string]>
> = {
  opt: ["opt_end", "OPT end date"],
  stem_opt: ["stem_opt_end", "STEM OPT end date"],
  h4_ead: ["ead_end", "EAD end date"],
};

export type PermitDate = { endsOn: string; consent: boolean };
export const NO_DATE: PermitDate = { endsOn: "", consent: false };

type Props = {
  draft: Draft;
  errors: Record<string, string>;
  onChange: (changed: Partial<Draft>) => void;
  date: PermitDate;
  onDate: (date: PermitDate) => void;
};

export function WorkStatusStep({ draft, errors, onChange, date, onDate }: Props) {
  const ask = draft.work_status ? DATE_FOR[draft.work_status] : undefined;
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted">
        So we can show only jobs you can legally take, and count your days. We never guess this. You
        can skip it and add it later in Me.
      </p>
      <WorkStatusField
        draft={draft}
        errors={errors}
        onChange={onChange}
        hideDatesLink
        onRemove={() => onChange({ work_status: null, work_status_consent: false })}
      />
      {ask && (
        <div className="flex flex-col gap-3 rounded-2xl bg-soft p-4">
          <label className="flex flex-col gap-1">
            {ask[1]} (optional)
            <input
              type="date"
              value={date.endsOn}
              onChange={(e) => onDate({ ...date, endsOn: e.target.value })}
              className="min-h-9 w-fit rounded-full border border-line-strong bg-surface px-3"
            />
          </label>
          {date.endsOn && (
            <Checkbox
              label="I agree CareerOS stores this date, locked with my own key, to count the days left. It is never sent to an AI, and I can delete it any time."
              checked={date.consent}
              onChange={(consent) => onDate({ ...date, consent })}
            />
          )}
        </div>
      )}
    </div>
  );
}
