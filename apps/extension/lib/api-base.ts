/** The CareerOS API origin, set at build time with WXT_API_BASE; only scheme, host and port are kept. */
export function apiBase(fromEnv: string | undefined): string {
  return new URL(fromEnv || "http://localhost:8000").origin;
}
