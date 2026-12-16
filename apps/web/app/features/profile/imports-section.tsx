import {
  ApiError,
  type ProfileImportsOut,
  getListProfileImportsQueryKey,
  useConfirmProfileImport,
  useImportProfileFacts,
  useListProfileImports,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";

// Same limit as the API; checked here first so a huge file never travels.
const MAX_BYTES = 50_000_000;
const TOO_BIG = "This file is bigger than 50 MB.";
const WRONG_TYPE = "We can read a LinkedIn data-export .zip or a JSON Resume .json file only.";
const UNREADABLE = "We could not read that file. Is it the LinkedIn .zip or a JSON Resume file?";

type Kind = keyof ProfileImportsOut;
const KINDS: [Kind, string][] = [
  ["work", "Work"],
  ["education", "Education"],
  ["skills", "Skills"],
  ["certifications", "Certifications"],
];

/** One line per item: the main name, then the other filled fields. */
function line(item: { status?: string }): string {
  const { status: _s, ...fields } = item;
  return Object.values(fields)
    .filter((v): v is string => typeof v === "string")
    .join(" · ");
}

export function ImportsSection({ profileId }: { profileId: string }) {
  const queryClient = useQueryClient();
  const imports = useListProfileImports(profileId);
  const [message, setMessage] = useState("");
  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: getListProfileImportsQueryKey(profileId) });
  const upload = useImportProfileFacts({
    mutation: {
      onSuccess: (result) => {
        const count = KINDS.reduce((n, [kind]) => n + (result[kind]?.length ?? 0), 0);
        setMessage(
          `Imported ${count} items to check.` +
            (result.skipped
              ? ` ${result.skipped} skipped (over 50 or holding a private number).`
              : ""),
        );
        return refresh();
      },
      onError: (error) =>
        setMessage(error instanceof ApiError && error.status === 413 ? TOO_BIG : UNREADABLE),
    },
  });
  const confirm = useConfirmProfileImport({ mutation: { onSuccess: refresh } });

  function choose(file: File | undefined) {
    if (!file) return;
    if (file.size > MAX_BYTES) setMessage(TOO_BIG);
    else if (!/\.(zip|json)$/i.test(file.name)) setMessage(WRONG_TYPE);
    else upload.mutate({ profileId, data: { file } });
  }

  const items = (kind: Kind) => imports.data?.[kind] ?? [];
  const empty = KINDS.every(([kind]) => items(kind).length === 0);
  return (
    <section aria-labelledby="imports-heading" className="flex max-w-3xl flex-col gap-4">
      <h2 id="imports-heading" className="text-h2 font-semibold">
        Imported from LinkedIn or a JSON Resume
      </h2>
      <p className="text-muted">
        Drop LinkedIn&rsquo;s &ldquo;Get a copy of your data&rdquo; .zip or a JSON Resume file.
        Every item waits here as unchecked until you confirm it; only confirmed items are used in
        your tailored resumes and exports.
      </p>
      <label className="flex flex-col gap-2">
        <span className="font-medium">Import a file (.zip or .json, up to 50 MB)</span>
        <input
          type="file"
          accept=".zip,.json,application/zip,application/json"
          disabled={upload.isPending}
          onChange={(event) => {
            choose(event.target.files?.[0]);
            event.target.value = "";
          }}
          className="text-small file:mr-3 file:min-h-11 file:rounded-full file:border file:border-line-strong file:bg-surface file:px-4 file:font-medium"
        />
      </label>
      <output className="block">{upload.isPending ? "Reading…" : message}</output>
      {imports.isError ? (
        <p role="alert">Your imported items could not be loaded.</p>
      ) : empty ? null : (
        KINDS.map(([kind, label]) =>
          items(kind).length === 0 ? null : (
            <div key={kind} className="flex flex-col gap-2">
              <h3 className="font-semibold">{label}</h3>
              <ul className="flex flex-col gap-2">
                {items(kind).map((item, index) => (
                  <li
                    key={`${kind}-${index}`}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-surface px-4 py-3"
                  >
                    <span className="min-w-0 [overflow-wrap:anywhere]">{line(item)}</span>
                    {item.status === "verified" ? (
                      <span className="text-small text-muted">Confirmed</span>
                    ) : (
                      <SecondaryButton
                        type="button"
                        disabled={confirm.isPending}
                        onClick={() => confirm.mutate({ profileId, kind, index })}
                        aria-label={`Confirm ${line(item)}`}
                      >
                        Confirm
                      </SecondaryButton>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ),
        )
      )}
    </section>
  );
}
