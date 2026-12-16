import {
  ApiError,
  type ApplicationImportMapping,
  type ApplicationImportRowOut,
  getListApplicationsQueryKey,
  getListFollowUpsQueryKey,
  useImportApplications,
  usePreviewApplicationImport,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";

import { PrimaryButton } from "../../components/button";
import { STAGE_LABELS } from "../../lib/stages";
import { PageHeader } from "../../shell/page-header";

const MAX_FILE = 2_000_000;
const MAX_ZIP = 50_000_000;
// The server reads "-" as "use no column for this field".
const NO_COLUMN = "-";
const FIELDS: [keyof ApplicationImportMapping, string][] = [
  ["company", "Company"],
  ["title", "Job title"],
  ["link", "Job link"],
  ["stage", "Stage"],
  ["applied_on", "Applied on"],
  ["notes", "Notes"],
];
const REASONS: Record<NonNullable<ApplicationImportRowOut["reason"]>, string> = {
  no_company_or_title: "no company or job title",
  bad_date: "the applied date is not a date",
  bad_link: "the link is not a normal web address",
  already_tracked: "already in your applications",
  repeated_in_file: "the same job is higher up in the file",
};
const TOO_BIG =
  "The file is over 2 MB (a LinkedIn .zip over 50 MB) or has more than 2,000 rows. Split it first.";

function applications(n: number) {
  return `${n} application${n === 1 ? "" : "s"}`;
}

/** D6: your own tracking spreadsheet becomes applications. Nothing is saved before you click Import. */
export function ImportPage() {
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState("");
  const preview = usePreviewApplicationImport();
  const queryClient = useQueryClient();
  const save = useImportApplications({
    mutation: {
      onSuccess: () =>
        Promise.all([
          queryClient.invalidateQueries({ queryKey: getListApplicationsQueryKey() }),
          queryClient.invalidateQueries({ queryKey: getListFollowUpsQueryKey() }),
        ]),
    },
  });

  function read(picked: File, mapping?: ApplicationImportMapping) {
    const limit = picked.name.toLowerCase().endsWith(".zip") ? MAX_ZIP : MAX_FILE;
    if (picked.size > limit) return setProblem(TOO_BIG);
    setProblem("");
    setFile(picked);
    save.reset();
    const chosen = Object.fromEntries(
      FIELDS.map(([field]) => [field, mapping?.[field] ?? NO_COLUMN]),
    );
    preview.mutate({ data: { file: picked, ...(mapping ? chosen : {}) } });
  }

  const failure = !preview.isError
    ? ""
    : preview.error instanceof ApiError && preview.error.status === 413
      ? TOO_BIG
      : preview.error instanceof ApiError && preview.error.status === 415
        ? "Choose a .csv or .xlsx file, or the LinkedIn data .zip."
        : "The file could not be read. Try again.";
  const result = preview.data;
  const adding = result?.rows.filter((row) => row.action === "create") ?? [];

  return (
    <>
      <PageHeader
        title="Import from a spreadsheet"
        purpose="Bring in the applications you tracked in Excel or Google Sheets, or the LinkedIn “Get a copy of your data” .zip as it is (its Job Applications and Saved Jobs; saved jobs come in as Saved). First you see what will happen to each row; nothing is saved until you click Import. Links are never opened."
      />
      <label className="flex max-w-2xl flex-col gap-2">
        <span className="font-medium">
          Spreadsheet (.csv or .xlsx, up to 2 MB) or LinkedIn .zip
        </span>
        <input
          type="file"
          accept=".csv,.xlsx,.zip,text/csv,application/zip,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          disabled={preview.isPending || save.isPending}
          onChange={(event) => {
            const picked = event.target.files?.[0];
            if (picked) read(picked);
            event.target.value = "";
          }}
          className="text-small file:mr-3 file:min-h-11 file:rounded-full file:border file:border-line-strong file:bg-surface file:px-4 file:font-medium"
        />
      </label>
      <p role="alert" className="mt-2 text-danger">
        {problem || failure}
      </p>

      {result && file && (
        <>
          {(result.format === "linkedin" || result.month_first_dates) && (
            <p className="mt-2 max-w-2xl">
              {result.format === "linkedin" &&
                "This is your LinkedIn Job Applications file. Its contact, resume and question columns are not read. "}
              {result.month_first_dates &&
                "Dates like 12/5/24 were read month first (5 December 2024)."}
            </p>
          )}
          <fieldset className="mt-4 flex flex-wrap gap-3">
            <legend className="mb-1 font-medium">Columns: which column holds what</legend>
            {FIELDS.map(([field, label]) => (
              <label key={field} className="flex flex-col gap-1 text-small">
                {label}
                <select
                  value={result.mapping[field] ?? NO_COLUMN}
                  disabled={preview.isPending}
                  onChange={(e) =>
                    read(file, {
                      ...result.mapping,
                      [field]: e.target.value === NO_COLUMN ? null : e.target.value,
                    })
                  }
                  className="min-h-11 rounded-full border border-line-strong bg-surface px-3"
                >
                  <option value={NO_COLUMN}>No column</option>
                  {result.headers.map((header, i) =>
                    header && header !== NO_COLUMN ? (
                      <option key={`${i}-${header}`} value={header}>
                        {header}
                      </option>
                    ) : null,
                  )}
                </select>
              </label>
            ))}
          </fieldset>

          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-separate border-spacing-y-1 text-left">
              <caption className="sr-only">What happens to each row</caption>
              <thead className="text-small text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">Row</th>
                  <th className="px-3 py-2 font-medium">Company</th>
                  <th className="px-3 py-2 font-medium">Job title</th>
                  <th className="px-3 py-2 font-medium">Stage</th>
                  <th className="px-3 py-2 font-medium">Applied on</th>
                  <th className="px-3 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody>
                {result.rows.map((row) => (
                  <tr key={row.line} className="bg-surface">
                    <td className="rounded-l-2xl px-3 py-2">{row.line}</td>
                    <td className="px-3 py-2">{row.company}</td>
                    <td className="px-3 py-2">{row.title}</td>
                    <td className="px-3 py-2">{STAGE_LABELS[row.stage]}</td>
                    <td className="px-3 py-2">{row.applied_on ?? ""}</td>
                    <td className="rounded-r-2xl px-3 py-2">
                      {row.reason ? `Skip: ${REASONS[row.reason]}` : "Add"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <PrimaryButton
              disabled={adding.length === 0 || save.isPending || preview.isPending || !!save.data}
              onClick={() =>
                save.mutate({
                  data: {
                    rows: adding.map(({ company, title, link, stage, applied_on, notes }) => ({
                      company,
                      title,
                      link,
                      stage,
                      applied_on,
                      notes,
                    })),
                  },
                })
              }
            >
              Import {applications(adding.length)}
            </PrimaryButton>
            <output>
              {save.data &&
                `Imported ${applications(save.data.created)}.` +
                  (save.data.skipped ? ` Skipped ${save.data.skipped}.` : "")}
              {save.isError && "The import did not finish. Nothing was saved. Try again."}
            </output>
          </div>
        </>
      )}
      <p className="mt-6">
        <Link to="/applications" className="font-medium text-primary underline">
          Back to Applications
        </Link>
      </p>
    </>
  );
}
