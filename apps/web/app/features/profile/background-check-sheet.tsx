import {
  type BackgroundCheckPeriod,
  type BackgroundCheckValue,
  useGetBackgroundCheckSheet,
} from "@careeros/api-client";
import { useState } from "react";

import { SecondaryButton } from "../../components/button";
import { ScrollBox } from "../../components/scroll-box";
import { LoadError } from "../../lib/load-error";
import { SafeLink } from "../../lib/safe-link";

// The person's own free Employment Data Report from The Work Number (FCRA), once every 12 months.
// Book: research/notes/parts/extras.md Q6 (CFPB listing). Only a link: nothing is fetched.
export const WORK_NUMBER_URL = "https://employees.theworknumber.com/";
const NO_PAYER = "not recorded: add who paid you";
const PAY: Record<string, string> = { w2: "W2", c2c: "C2C, your own company", "1099": "1099" };
const gap = (what: string) => `[please fill: ${what}]`;

function payer(p: BackgroundCheckPeriod): string | null {
  if (!p.employer_of_record) return null;
  const pay = p.pay_type ? ` (${PAY[p.pay_type.value] ?? p.pay_type.value})` : "";
  return p.employer_of_record.value + pay;
}

/** What the person pastes into a background-check form; each gap reads "[please fill: …]". */
export function sheetText(periods: BackgroundCheckPeriod[]): string {
  const blocks = periods.map((p) => {
    const paidBy = payer(p);
    return [
      `${p.dates?.value ?? gap("dates")}: ${p.role.value || gap("role")}`,
      `Employer of record (who paid me): ${paidBy ?? gap("employer of record")}`,
      `Client: ${p.client?.value ?? gap("client")}`,
      `Vendor: ${p.vendor?.value ?? gap("vendor, or none")}`,
      `Verification: ${p.employer_of_record ? `HR at ${p.employer_of_record.value}` : gap("employer of record")}, ${gap("HR contact")}`,
    ].join("\n");
  });
  return blocks.join("\n\n");
}

function Cell({
  value,
  empty = "not recorded",
}: {
  value: BackgroundCheckValue | null;
  empty?: string;
}) {
  if (!value?.value) return <span className="text-muted">{empty}</span>;
  return (
    <>
      <bdi>{value.value}</bdi>
      <span className="block text-muted">
        line {value.line}
        {value.source === "confirmed" ? ", you confirmed" : ""}
      </span>
    </>
  );
}

/** Each job on the newest resume as a background-check form asks for it. Only re-orders the
 * person's own data; who paid them is never guessed. */
export function BackgroundCheckSheet() {
  const sheet = useGetBackgroundCheckSheet();
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);

  let body;
  if (sheet.isPending) body = <div aria-hidden="true" className="h-24 rounded-card bg-soft" />;
  else if (sheet.isError) {
    body = <LoadError what="The sheet" error={sheet.error} onRetry={() => void sheet.refetch()} />;
  } else if (sheet.data.periods.length === 0) {
    body = (
      <p className="text-muted">
        {sheet.data.resume_id
          ? "No dated jobs were found in your newest resume, so the sheet is empty."
          : "No resume yet. Upload one above and this sheet fills from it."}
      </p>
    );
  } else {
    const { periods, warnings, more_lines } = sheet.data;
    const copy = () =>
      // With no clipboard the call throws inside then(), so the person sees "Copy did not work".
      Promise.resolve(sheetText(periods))
        .then((text) => navigator.clipboard.writeText(text))
        .then(
          () => setCopied("yes"),
          () => setCopied("failed"),
        );
    body = (
      <>
        <ScrollBox label="Your jobs for a background check">
          <table className="w-full text-left text-small">
            <caption className="sr-only">Your jobs for a background check</caption>
            <thead className="text-muted">
              <tr>
                <th scope="col">Dates</th>
                <th scope="col">Role</th>
                <th scope="col">Client</th>
                <th scope="col">Vendor</th>
                <th scope="col">Who paid you (employer of record)</th>
                <th scope="col">Who verifies</th>
              </tr>
            </thead>
            <tbody>
              {periods.map((p) => (
                <tr key={p.line} className="align-top">
                  <td>
                    <Cell value={p.dates} />
                    {p.date_checks.length > 0 && (
                      <a href="#resume-date-checks" className="block text-primary underline">
                        See the date note
                      </a>
                    )}
                  </td>
                  <th scope="row" className="font-normal">
                    <Cell value={p.role} />
                  </th>
                  <td>
                    <Cell value={p.client} />
                  </td>
                  <td>
                    <Cell value={p.vendor} />
                  </td>
                  <td>
                    <Cell value={p.employer_of_record} empty={NO_PAYER} />
                    {p.pay_type && <span className="block">{PAY[p.pay_type.value]}</span>}
                  </td>
                  <td>
                    {p.employer_of_record ? (
                      <>
                        HR at <bdi>{p.employer_of_record.value}</bdi>
                      </>
                    ) : (
                      <span className="text-muted">{NO_PAYER}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollBox>
        {more_lines && (
          <p className="text-small">
            Only the first 400 lines of your resume were read; older jobs below that are not in this
            sheet.
          </p>
        )}
        {warnings.length > 0 && (
          <ul className="flex list-disc flex-col gap-1 rounded-card bg-soft py-3 pr-4 pl-8 text-small">
            {warnings.map((w) => (
              <li key={w.line}>
                <bdi>{w.message}</bdi> <span className="text-muted">(line {w.line})</span>
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <SecondaryButton onClick={() => void copy()}>Copy the sheet as text</SecondaryButton>
          {copied && (
            <output className="text-small">
              {copied === "yes"
                ? "Copied. Fill each “[please fill: …]” before you send it."
                : "Copy did not work: select the text and copy it yourself."}
            </output>
          )}
        </div>
      </>
    );
  }

  return (
    <section aria-labelledby="background-check-heading" className="flex max-w-3xl flex-col gap-3">
      <h2 id="background-check-heading" className="text-h2 font-semibold">
        Background check sheet
      </h2>
      <p className="text-muted">
        Background checks usually confirm each job with the company that paid you. This puts your
        resume lines in that order. Nothing is sent or saved.
      </p>
      {body}
      <p className="text-small">
        You can ask for your own free employment-data report:{" "}
        <SafeLink href={WORK_NUMBER_URL}>The Work Number report</SafeLink>{" "}
        <span className="text-muted">
          (opens their site in a new tab; CareerOS never signs in there)
        </span>
      </p>
    </section>
  );
}
