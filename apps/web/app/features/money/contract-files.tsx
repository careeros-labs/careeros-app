import {
  ApiError,
  type ContractFileOut,
  getDownloadContractFileUrl,
  getListContractFilesQueryKey,
  useDeleteContractFile,
  useListContractFiles,
  useUploadContractFile,
} from "@careeros/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useId, useRef, useState } from "react";

import { PrimaryButton } from "../../components/button";
import { focusAfterRemove, focusOnOpen, useAskFirst } from "../../lib/focus-later";
import { dateText } from "./words";

const input = "min-h-9 rounded-xl border border-line-strong bg-surface px-3";
const MAX_BYTES = 10_000_000; // the API's limit, checked here first so a big file never travels
const KINDS: Record<ContractFileOut["kind"], string> = {
  msa: "MSA (master agreement)",
  work_order: "Work order",
  extension: "Extension",
  coi: "Certificate of insurance",
  invoice: "Invoice",
  timesheet: "Timesheet",
  rtr: "RTR",
  contract: "Contract",
  other: "Other",
};
const size = new Intl.NumberFormat("en", { style: "unit", unit: "kilobyte" });

function problem(error: unknown): string {
  if (error instanceof ApiError && error.status === 413) return "This file is bigger than 10 MB.";
  if (error instanceof ApiError && error.status === 415) {
    const reason = (error.details as { reason?: string } | undefined)?.reason;
    return reason === "too complex to read"
      ? "This file is too complex. Save it as a simpler PDF or DOCX and try again."
      : "Only PDF and Word (.docx) files.";
  }
  return "The file was not added. Try again.";
}

function FileItem({ file, headingId }: { file: ContractFileOut; headingId: string }) {
  const queryClient = useQueryClient();
  const self = useRef<HTMLLIElement>(null);
  const ask = useAskFirst();
  const remove = useDeleteContractFile({
    mutation: {
      onSettled: () =>
        queryClient.invalidateQueries({
          queryKey: getListContractFilesQueryKey(file.contract_id),
        }),
    },
  });
  const about = [KINDS[file.kind], file.label].filter(Boolean).join(" · ");
  return (
    <li ref={self} className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <bdi className="font-medium [overflow-wrap:anywhere]">{file.name}</bdi>
      <span className="text-small text-muted">
        <bdi>{about}</bdi> · {size.format(Math.ceil(file.size_bytes / 1000))} ·{" "}
        {dateText(file.created_at)}
      </span>
      <a
        href={getDownloadContractFileUrl(file.contract_id, file.id)}
        aria-label={`Download ${file.name}`}
        className="font-medium text-primary underline"
      >
        Download
      </a>
      {ask.asking ? (
        <>
          <button
            type="button"
            disabled={remove.isPending}
            aria-label={`Yes, delete ${file.name}`}
            onClick={() =>
              remove.mutate(
                { contractId: file.contract_id, fileId: file.id },
                {
                  onSuccess: () =>
                    focusAfterRemove(self.current, document.getElementById(headingId)),
                },
              )
            }
            onKeyDown={ask.keepOnEscape}
            className="font-medium underline"
          >
            Yes, delete
          </button>
          <button
            type="button"
            ref={focusOnOpen}
            onClick={ask.keep}
            onKeyDown={ask.keepOnEscape}
            className="underline"
          >
            Keep it
          </button>
        </>
      ) : (
        <button
          type="button"
          ref={ask.askRef}
          onClick={ask.ask}
          aria-label={`Delete ${file.name}`}
          className="underline"
        >
          Delete
        </button>
      )}
      {remove.isError && (
        <span role="alert" className="text-small">
          Not deleted. Try again.
        </span>
      )}
    </li>
  );
}

/** The person's own contract, work order and RTR files: kept locked with their key, never read. */
export function ContractFilesSection({ contractId }: { contractId: string }) {
  const headingId = useId();
  const formId = useId();
  const queryClient = useQueryClient();
  const files = useListContractFiles(contractId);
  const fileInput = useRef<HTMLInputElement>(null);
  const [picked, setPicked] = useState<File | null>(null);
  const [kind, setKind] = useState<ContractFileOut["kind"]>("msa");
  const [label, setLabel] = useState("");
  const [message, setMessage] = useState("");
  const upload = useUploadContractFile({
    mutation: {
      onSuccess: () => {
        setMessage("The file is kept.");
        setLabel("");
        setPicked(null);
        if (fileInput.current) fileInput.current.value = "";
      },
      onError: (error) => setMessage(problem(error)),
      onSettled: () =>
        queryClient.invalidateQueries({ queryKey: getListContractFilesQueryKey(contractId) }),
    },
  });

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!picked) return setMessage("Choose a file first.");
    if (picked.size > MAX_BYTES) return setMessage("This file is bigger than 10 MB.");
    upload.mutate({ contractId, data: { file: picked, kind, label: label.trim() || null } });
  }

  const items = files.data?.items ?? [];
  return (
    <section
      aria-labelledby={headingId}
      className="flex flex-col gap-3 rounded-2xl border border-line p-4"
    >
      <h2 id={headingId} tabIndex={-1} className="text-h2 font-semibold">
        Files
      </h2>
      <p className="text-muted">
        Your contract, work order or RTR. Kept locked with your own key; only you can download them.
        We never read them.
      </p>
      {files.isPending ? (
        <p className="text-muted">Loading the files…</p>
      ) : files.isError ? (
        <p role="alert">The files could not be loaded.</p>
      ) : items.length === 0 ? (
        <p className="text-muted">No files yet.</p>
      ) : (
        <ul aria-label="Files kept" className="flex flex-col gap-2">
          {items.map((file) => (
            <FileItem key={file.id} file={file} headingId={headingId} />
          ))}
        </ul>
      )}
      <form aria-labelledby={formId} onSubmit={save} className="flex flex-col gap-2">
        <h3 id={formId} className="font-semibold">
          Add a file
        </h3>
        <label className="flex flex-col gap-1">
          <span className="font-medium">File (PDF or Word, up to 10 MB)</span>
          <input
            ref={fileInput}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(e) => setPicked(e.target.files?.[0] ?? null)}
            className="text-small file:mr-3 file:min-h-9 file:rounded-full file:border file:border-line-strong file:bg-surface file:px-4 file:font-medium"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">What it is</span>
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value as ContractFileOut["kind"])}
            className={`${input} self-start`}
          >
            {Object.entries(KINDS).map(([value, text]) => (
              <option key={value} value={value}>
                {text}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">Short label (optional)</span>
          <input
            value={label}
            maxLength={100}
            onChange={(e) => setLabel(e.target.value)}
            className={input}
          />
        </label>
        <div>
          <PrimaryButton type="submit" busy={upload.isPending}>
            Add file
          </PrimaryButton>
        </div>
        <output className="text-small">{message}</output>
      </form>
    </section>
  );
}
