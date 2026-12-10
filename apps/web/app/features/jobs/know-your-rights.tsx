import { SafeLink } from "../../lib/safe-link";

// Fixed text, each point with the official page it comes from. No state-by-state claims: we only
// say what the sources below say.
const RIGHTS: [title: string, words: string, source: string, sourceName: string][] = [
  [
    "You never pay to apply",
    "A real employer or vendor never asks you to pay to apply, for training or for equipment. A request for a fee is a warning sign.",
    "https://www.consumer.ftc.gov/consumer-alerts/2026/04/job-offer-text-probably-scam",
    "FTC: fake job offers",
  ],
  [
    "Background checks",
    "Before a background check you are usually asked to sign a consent form; read what it allows. A US law (the FCRA) lets you see and fix the reports companies keep about you.",
    "https://www.consumerfinance.gov/consumer-tools/credit-reports-and-scores/consumer-reporting-companies/companies-list/work-number",
    "CFPB: see your own report",
  ],
  [
    "E-Verify",
    "E-Verify checks that a new hire may work in the US. It runs only after you accept a job offer; an employer may not use it to screen you before that.",
    "https://www.e-verify.gov/faq/when-is-the-earliest-i-can-create-a-case-in-e-verify",
    "E-Verify: when a case can start",
  ],
];

/** Shown when a job gives no pay: a neutral reminder, and short rights you can open. */
export function KnowYourRights() {
  return (
    <div className="flex flex-col gap-1 pt-2 text-small">
      <p>Some US states and cities require a pay range in job posts; you can ask for it.</p>
      <details>
        <summary className="min-h-6 cursor-pointer font-medium text-primary underline">
          Know your rights
        </summary>
        <ul className="mt-2 flex flex-col gap-2">
          {RIGHTS.map(([title, words, source, sourceName]) => (
            <li key={title}>
              <span className="font-medium">{title}: </span>
              {words} <SafeLink href={source}>{sourceName}</SafeLink>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-muted">General information, not legal advice.</p>
      </details>
    </div>
  );
}
