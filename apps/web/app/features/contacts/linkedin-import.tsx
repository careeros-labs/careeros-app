import {
  ApiError,
  type ImportPreviewOut,
  getListPeopleQueryKey,
  useImportLinkedin,
  usePreviewLinkedinImport,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { PrimaryButton } from "../../components/button";

// Same limit as the API; checked here first so a wrong file never travels.
const MAX_BYTES = 2_000_000;
const RESULT = { new: "New", existing: "Already a contact." } as const;

function problem(error: unknown): string {
  if (error instanceof ApiError && error.status === 413) return "The file is larger than 2 MB.";
  if (error instanceof ApiError && error.status === 422) {
    return "This is not a LinkedIn Connections.csv file. In LinkedIn: Settings → Data privacy → Get a copy of your data → Connections.";
  }
  return "Could not read the file. Try again.";
}

function Preview({ preview }: { preview: ImportPreviewOut }) {
  const { counts } = preview;
  const cell = "border-b border-line px-3 py-1 text-left align-top";
  return (
    <>
      <p>
        {counts.new} new, {counts.existing} already a contact, {counts.bad} cannot be imported.
      </p>
      {!preview.has_contact_columns && (
        <p className="text-small text-muted">
          This export has no emails, companies or positions: LinkedIn leaves them out of exports
          made from 20 Dec 2026.
        </p>
      )}
      <div className="max-h-80 overflow-auto">
        <table aria-label="Rows in the file" className="w-full border-collapse text-small">
          <thead>
            <tr>
              <th scope="col" className={cell}>
                Line
              </th>
              <th scope="col" className={cell}>
                Name
              </th>
              <th scope="col" className={cell}>
                Company
              </th>
              <th scope="col" className={cell}>
                Result
              </th>
            </tr>
          </thead>
          <tbody>
            {preview.rows.map((row) => (
              <tr key={row.line}>
                <td className={cell}>{row.line}</td>
                <td className={cell}>
                  <bdi>{row.name || "—"}</bdi>
                </td>
                <td className={cell}>
                  <bdi>{row.company ?? ""}</bdi>
                </td>
                <td className={cell}>{row.status === "bad" ? row.reason : RESULT[row.status]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

/** Network → Contacts: the user's own LinkedIn Connections.csv, a preview, then Import. */
export function LinkedinImport() {
  const queryClient = useQueryClient();
  const id = useId();
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const preview = usePreviewLinkedinImport({
    mutation: { onError: (error) => setMessage(problem(error)) },
  });
  const save = useImportLinkedin({
    mutation: {
      onSuccess: (done) => {
        setMessage(`Added ${done.created} contact${done.created === 1 ? "" : "s"}.`);
        preview.reset();
        return queryClient.invalidateQueries({ queryKey: getListPeopleQueryKey() });
      },
      onError: (error) => setMessage(problem(error)),
    },
  });

  function choose(chosen: File | undefined) {
    preview.reset();
    setMessage(null);
    if (!chosen) return;
    if (chosen.size > MAX_BYTES) return setMessage("The file is larger than 2 MB.");
    setFile(chosen);
    preview.mutate({ data: { file: chosen } });
  }

  const fresh = preview.data?.counts.new ?? 0;
  return (
    <section
      aria-label="Import from LinkedIn"
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <p className="text-small text-muted">
        Use your own LinkedIn data export: Settings → Data privacy → Get a copy of your data →
        Connections. CareerOS reads only this file and never contacts LinkedIn.
      </p>
      <label htmlFor={`${id}-file`} className="text-small font-medium">
        Connections.csv from your LinkedIn export
      </label>
      <input
        id={`${id}-file`}
        type="file"
        accept=".csv,text/csv"
        onChange={(event) => choose(event.target.files?.[0])}
      />
      {preview.isPending && <p className="text-muted">Reading the file…</p>}
      {preview.data && <Preview preview={preview.data} />}
      {preview.data && file && (
        <div>
          <PrimaryButton
            disabled={fresh === 0 || save.isPending}
            onClick={() => save.mutate({ data: { file } })}
          >
            {`Import ${fresh} new contact${fresh === 1 ? "" : "s"}`}
          </PrimaryButton>
        </div>
      )}
      <output className="text-small">{message}</output>
    </section>
  );
}
