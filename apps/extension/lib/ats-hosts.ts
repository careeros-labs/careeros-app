// The only pages the extension runs on: applicant pages of company application systems. Exact hosts,
// so recruiter tools on the same domains (app.greenhouse.io, hire.lever.co) and job boards are never matched.
export const ATS_HOSTS = [
  "https://boards.greenhouse.io/*",
  "https://job-boards.greenhouse.io/*",
  "https://jobs.lever.co/*",
  "https://jobs.ashbyhq.com/*",
  "https://apply.workable.com/*",
  "https://*.myworkdayjobs.com/*",
];
