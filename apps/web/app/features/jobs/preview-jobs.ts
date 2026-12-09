import type { Tone } from "../../components/card";

// PREVIEW DATA ONLY: fictional jobs that show the Jobs page design until the jobs API exists.
export const WORK_TYPES = ["C2C", "W2", "1099"] as const;

export type PreviewJob = {
  id: string;
  title: string;
  company: string;
  companyType: "Direct employer" | "Staffing agency" | "Prime vendor" | "Unknown";
  city: string;
  remote: boolean;
  postedDaysAgo: number;
  match: number;
  skills: string[];
  workType?: (typeof WORK_TYPES)[number];
  // Hourly rate and where it was read, for example "the posting".
  pay?: { perHour: number; source: string };
  tone: Tone;
};

export const PREVIEW_JOBS: PreviewJob[] = [
  {
    id: "p1",
    title: "Senior Data Engineer",
    company: "Lakeside Talent Partners",
    companyType: "Staffing agency",
    city: "Dallas, TX",
    remote: true,
    postedDaysAgo: 0,
    match: 91,
    skills: ["Python", "Spark", "AWS"],
    workType: "C2C",
    pay: { perHour: 75, source: "the posting" },
    tone: "mint",
  },
  {
    id: "p2",
    title: "Backend Developer (Java)",
    company: "Example Bank",
    companyType: "Direct employer",
    city: "Charlotte, NC",
    remote: false,
    postedDaysAgo: 1,
    match: 84,
    skills: ["Java", "Spring Boot", "Kafka"],
    workType: "W2",
    tone: "sky",
  },
  {
    id: "p3",
    title: "Cloud DevOps Engineer",
    company: "Bluebird Consulting",
    companyType: "Staffing agency",
    city: "Austin, TX",
    remote: true,
    postedDaysAgo: 2,
    match: 78,
    skills: ["Terraform", "Kubernetes", "Azure"],
    workType: "1099",
    pay: { perHour: 68, source: "a recruiter email" },
    tone: "butter",
  },
  {
    id: "p4",
    title: "React Front-End Developer",
    company: "Maple Data Co.",
    companyType: "Direct employer",
    city: "Denver, CO",
    remote: true,
    postedDaysAgo: 4,
    match: 72,
    skills: ["React", "TypeScript", "Testing"],
    tone: "lavender",
  },
  {
    id: "p5",
    title: "QA Automation Engineer",
    company: "Harbor Staffing Group",
    companyType: "Staffing agency",
    city: "Phoenix, AZ",
    remote: false,
    postedDaysAgo: 6,
    match: 69,
    skills: ["Selenium", "Python", "CI"],
    workType: "C2C",
    pay: { perHour: 55, source: "the posting" },
    tone: "peach",
  },
  {
    id: "p6",
    title: "Salesforce Developer",
    company: "Example Health",
    companyType: "Direct employer",
    city: "Columbus, OH",
    remote: true,
    postedDaysAgo: 9,
    match: 63,
    skills: ["Apex", "Lightning", "SOQL"],
    workType: "W2",
    pay: { perHour: 62, source: "the posting" },
    tone: "rose",
  },
];
