import {
  type EngagementIn,
  type EngagementText,
  ApiError,
  type ResumeEngagementOut,
  type ResumeOut,
  getGetResumeEngagementsQueryKey,
  useConfirmResumeEngagement,
  useGetResumeEngagements,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton } from "../../components/button";

type Name = "employer_of_record" | "client" | "vendor" | "implementation_partner";
const NAMES: [Name, string][] = [
  ["employer_of_record", "Who pays you (employer of record)"],
  ["client", "Client"],
  ["vendor", "Vendor"],
  ["implementation_partner", "Implementation partner"],
];
const TAX = { w2: "W2", c2c: "C2C", "1099": "1099" } as const;
type Tax = keyof typeof TAX;
const REFUSED = "Could not save. Check the values (no account or ID numbers) and try again.";
const CLASHED = "This was saved somewhere else at the same time. Reload the page, then save again.";

type Values = Record<Name, string> & { tax_type: Tax | ""; tools: string };

/** What the person confirmed wins; otherwise the draft read from the resume. */
function start(entry: ResumeEngagementOut): Values {
  const mine = entry.confirmed;
  const pick = (name: Name) => (mine ? (mine[name] ?? "") : (entry[name]?.value ?? ""));
  const tools = mine ? (mine.environment_tools ?? []) : entry.environment_tools.map((t) => t.value);
  return {
    employer_of_record: pick("employer_of_record"),
    client: pick("client"),
    vendor: pick("vendor"),
    implementation_partner: pick("implementation_partner"),
    tax_type: (mine ? mine.tax_type : entry.tax_type?.value) ?? "",
    tools: tools.join(", "),
  };
}

function toBody(values: Values): EngagementIn {
  const text = (name: Name) => values[name].trim() || null;
  return {
    employer_of_record: text("employer_of_record"),
    client: text("client"),
    vendor: text("vendor"),
    implementation_partner: text("implementation_partner"),
    tax_type: values.tax_type || null,
    environment_tools: values.tools
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean),
  };
}

function From({ id, cited }: { id: string; cited: EngagementText }) {
  return (
    <span id={id} className="text-small text-muted">
      From line {cited.line}
    </span>
  );
}

function Entry({ resumeId, entry }: { resumeId: string; entry: ResumeEngagementOut }) {
  const queryClient = useQueryClient();
  const id = useId();
  const [values, setValues] = useState(() => start(entry));
  const [changed, setChanged] = useState(false);
  const save = useConfirmResumeEngagement({
    mutation: {
      onSuccess: () => {
        setChanged(false);
        return queryClient.invalidateQueries({
          queryKey: getGetResumeEngagementsQueryKey(resumeId),
        });
      },
    },
    // The version this screen loaded: an older one is refused, so two tabs never overwrite.
    request: entry.confirmed
      ? { headers: { "If-Match": `"${entry.confirmed.version}"` } }
      : undefined,
  });
  const done = entry.confirmed !== null || save.isSuccess;
  const set = (patch: Partial<Values>) => {
    setChanged(true);
    setValues((now) => ({ ...now, ...patch }));
  };
  const status = done && changed ? "Changed, not saved yet" : done ? "Confirmed" : null;
  return (
    <fieldset className="flex flex-col gap-3 rounded-2xl border border-line p-4">
      <legend className="px-1 font-medium">Entry at line {entry.line}</legend>
      <p className={status ? "text-small font-medium" : "text-small text-warn"}>
        {status ?? "Draft: check each value"}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {NAMES.map(([name, label]) => {
          const cited = entry.confirmed ? null : entry[name];
          return (
            <div key={name} className="flex flex-col gap-1">
              <label className="flex flex-col gap-1 font-medium">
                {label}
                <input
                  type="text"
                  maxLength={200}
                  aria-describedby={cited ? `${id}-${name}` : undefined}
                  value={values[name]}
                  onChange={(event) => set({ [name]: event.target.value })}
                  className="min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal"
                />
              </label>
              {cited && <From id={`${id}-${name}`} cited={cited} />}
            </div>
          );
        })}
        <label className="flex flex-col gap-1 font-medium">
          Tax type
          <select
            value={values.tax_type}
            onChange={(event) => set({ tax_type: event.target.value as Tax | "" })}
            className="min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal"
          >
            <option value="">Not given</option>
            {Object.entries(TAX).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 font-medium">
          Tools (separate with commas)
          <input
            type="text"
            value={values.tools}
            onChange={(event) => set({ tools: event.target.value })}
            className="min-h-11 rounded-full border border-line-strong bg-surface px-3 font-normal"
          />
        </label>
      </div>
      {save.isError && (
        <p role="alert" className="text-small text-danger">
          {save.error instanceof ApiError && save.error.status === 409 ? CLASHED : REFUSED}
        </p>
      )}
      <div>
        <PrimaryButton
          disabled={save.isPending}
          onClick={() => save.mutate({ resumeId, line: entry.line, data: toBody(values) })}
        >
          {entry.confirmed ? "Save changes" : "Confirm"}
        </PrimaryButton>
      </div>
    </fieldset>
  );
}

/** CO-PARSE-02: the contractor fields read from the resume, as drafts the person confirms. */
export function ContractEntries({ resume }: { resume: ResumeOut }) {
  const entries = useGetResumeEngagements(resume.id);
  const headingId = `contract-${resume.id}`;
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <h3 id={headingId} className="font-semibold">
        Contract details<span className="sr-only"> of {resume.filename}</span>
      </h3>
      <p className="text-small text-muted">
        Read from your resume by rules, never guessed. Check each value; we use only what you
        confirm.
      </p>
      {entries.isPending ? (
        <p className="text-muted">Loading the contract details…</p>
      ) : entries.isError ? (
        <p role="alert">
          The contract details could not be loaded.{" "}
          <button type="button" onClick={() => void entries.refetch()} className="underline">
            Try again
          </button>
        </p>
      ) : entries.data.items.length === 0 ? (
        <p className="text-muted">
          No client, vendor or employer lines found. Nothing to check here.
        </p>
      ) : (
        entries.data.items.map((entry) => (
          <Entry key={entry.line} resumeId={resume.id} entry={entry} />
        ))
      )}
    </section>
  );
}
