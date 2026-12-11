import type { MailMessageOut, MailTrackOut } from "@careeros/api-client";

import { makeApplication } from "./applications";
import { makeJob } from "./jobs";

/** What Track this job answers for a vendor mail: a new application at Screening and the job as the
 * mail stated it (here no location and no tax terms, so those rows stay empty). */
export function makeTracked(
  mail: MailMessageOut,
  outcome: MailTrackOut["outcome"] = "tracked",
): MailTrackOut {
  const application =
    mail.application ??
    makeApplication({
      id: "0193b0a0-0000-7000-8000-0000000000f9",
      stage: "screening",
      job: {
        id: "0193b0a0-0000-7000-8000-00000000a009",
        title: "Data Engineer, Dallas",
        company_name: null,
        workplace: null,
      },
    });
  const job = makeJob({
    id: application.job.id,
    title: application.job.title,
    company: null,
    locations: [],
    workplace: null,
    workplace_quote: null,
    tax_terms: { value: [] },
    pay: {
      min: { amount: "65", currency: "USD", period: "hour" },
      max: null,
      quote: "Rate: $65/hr",
    },
    end_client: {
      value: "Fenwick",
      quote: "End client: Fenwick",
      source: "rules",
      confidence: 0.9,
    },
  });
  return { outcome, application, job, mail: { ...mail, application } };
}
