// The last jobs opened on this device, for the command palette. Only ids and titles, never more.
const KEY = "careeros.recent-jobs";
const MAX = 5;

export type RecentJob = { id: string; title: string };

export function recentJobs(): RecentJob[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(value)
      ? value.filter(
          (job): job is RecentJob => typeof job?.id === "string" && typeof job?.title === "string",
        )
      : [];
  } catch {
    return [];
  }
}

export function forgetRecentJobs() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing was stored.
  }
}

export function rememberJob(job: RecentJob) {
  const jobs = [{ id: job.id, title: job.title }, ...recentJobs().filter((j) => j.id !== job.id)];
  try {
    localStorage.setItem(KEY, JSON.stringify(jobs.slice(0, MAX)));
  } catch {
    // Not remembered on this device; nothing else depends on it.
  }
}
