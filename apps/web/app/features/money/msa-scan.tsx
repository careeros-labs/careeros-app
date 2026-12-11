import { useScanContractText } from "@careeros/api-client";
import { useId, useState } from "react";

import { SecondaryButton } from "../../components/button";

/** Paste contract text, press Scan, see the risky words with a little text around each. Fixed word
 * lists (no AI); the text is not stored; not legal advice. */
export function MsaScan() {
  const id = useId();
  const [text, setText] = useState("");
  const scan = useScanContractText();
  const result = scan.data;
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <h2 id={id} className="font-semibold">
        Scan contract text for risky words
      </h2>
      <label className="text-small">
        Paste the contract or the vendor's request
        <textarea
          className="mt-1 w-full rounded border border-line p-2"
          rows={5}
          maxLength={60000}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <div>
        <SecondaryButton
          busy={scan.isPending}
          onClick={() => text.trim() && scan.mutate({ data: { text } })}
        >
          Scan
        </SecondaryButton>
      </div>
      {scan.isError && (
        <p role="alert" className="text-small text-danger">
          That did not work. Try again.
        </p>
      )}
      {result && (
        <div className="text-small">
          {result.hits.length === 0 && <output>No words from the list were found.</output>}
          <ul className="flex flex-col gap-2">
            {result.hits.map((h) => (
              <li key={h.key}>
                <p className="font-medium">
                  {h.label} ({h.count})
                </p>
                {h.excerpts.map((x) => (
                  <p key={x} className="text-muted">
                    <bdi>…{x}…</bdi>
                  </p>
                ))}
              </li>
            ))}
          </ul>
          <p className="text-muted">{result.note}</p>
        </div>
      )}
    </section>
  );
}
