import type { ApplicationJobOut } from "@careeros/api-client";

/** "Sam Lee (Example Staffing)" → "Sam": the first word before a comma or a bracket. */
export function firstName(withWhom: string | null): string | null {
  return withWhom?.split(/[,(]/)[0]?.trim().split(/\s+/)[0] || null;
}

type DraftParts = {
  job: Pick<ApplicationJobOut, "title" | "company_name">;
  withWhom: string | null | undefined;
  topic: string | null | undefined;
  myName: string | null | undefined;
};

/** A fixed thank-you email; anything unknown stays a [blank] for the person to fill in. */
export function thankYouDraft({ job, withWhom, topic, myName }: DraftParts): string {
  return (
    `Subject: Thank you — ${job.title}\n\n` +
    `Hi ${firstName(withWhom ?? null) ?? "[Name]"},\n\n` +
    `Thank you for speaking with me about the ${job.title} role at ${job.company_name ?? "[Company]"}. ` +
    `I appreciated learning about ${topic || "[something you talked about]"}. ` +
    "I'm interested in the opportunity and happy to provide any additional information.\n\n" +
    `Best,\n${myName || "[Your name]"}`
  );
}
