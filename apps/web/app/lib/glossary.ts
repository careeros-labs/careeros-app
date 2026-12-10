// Special words explained in plain English where they appear. Ported from careeros careeros/web/glossary.py
// (ghosted, follow-up and fit score are new). Work words are general information, not legal advice.
export const GLOSSARY = {
  C2C: {
    meaning:
      "Corp-to-corp: you bill through your own company, not as an employee. Your company handles your tax.",
    example: "You bill $70 an hour; your company pays the taxes.",
  },
  W2: {
    meaning: "You are an employee. The company takes tax out of your pay and sends you a W-2 form.",
    example: "$40 an hour, with tax already taken out.",
  },
  "1099": {
    meaning:
      "You work for yourself. Nobody takes tax out of your pay, so you pay it yourself later.",
    example: "Paid $5,000 with no tax taken out: you save some of it for tax.",
  },
  RTR: {
    meaning:
      "Right to represent: your written OK for one vendor to send your profile to one client.",
    example: "Vendor A has your RTR for Bank X, so vendor B must not send you there.",
  },
  vendor: {
    meaning:
      "A staffing company that finds people for contract jobs and keeps part of the hourly rate.",
    example: "Client pays $80 an hour, vendor pays you $65.",
  },
  "end client": {
    meaning: "The company where the work is really done, at the end of the vendor chain.",
    example: "Vendor → partner → Bank X: Bank X is the end client.",
  },
  "prime vendor": {
    meaning: "The staffing company that has the direct contract with the end client.",
    example: "Bank X → prime vendor A → vendor B → you.",
  },
  ATS: {
    meaning:
      "Applicant tracking system: the software a company uses to collect and sort job applications.",
    example: "Greenhouse, Lever and Workday are ATS tools.",
  },
  "E-Verify": {
    meaning: "A US government online check that an employer uses to confirm you may work.",
    example: "STEM OPT employers must use it.",
  },
  ghosted: {
    meaning:
      "The employer stopped answering and never said yes or no. CareerOS calls this No reply.",
    example: "You applied 30 days ago and heard nothing since: ghosted.",
  },
  "follow-up": {
    meaning: "A short, polite message that asks about your application after some quiet days.",
    example: "Applied on 1 Dec, no answer by 8 Dec: send a follow-up.",
  },
  "fit score": {
    meaning:
      "A number from 0 to 100 that shows how well a job matches your preferences. Higher is better.",
    example: "Fit 86: the pay, the place and the job type all match.",
  },
} as const satisfies Record<string, { meaning: string; example: string }>;

export type GlossaryWord = keyof typeof GLOSSARY;
