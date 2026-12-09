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

/** True when `url` is on one of the hosts above (https only), e.g. an embedded application form. */
export function isAtsUrl(url: string | undefined): boolean {
  const parsed = url ? URL.parse(url) : null;
  if (parsed?.protocol !== "https:") return false;
  return ATS_HOSTS.some((pattern) => {
    const host = pattern.slice("https://".length, -"/*".length);
    return host.startsWith("*.")
      ? parsed.hostname.endsWith(host.slice(1))
      : parsed.hostname === host;
  });
}
