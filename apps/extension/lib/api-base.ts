/**
 * The CareerOS API origin, set at build time with WXT_API_BASE; only scheme, host and port are
 * kept. Tokens travel to it, so it must be https, except http://localhost in development and e2e
 * builds.
 */
export function apiBase(fromEnv: string | undefined, mode: string): string {
  const url = new URL(fromEnv || "http://localhost:8000");
  const localTest =
    url.protocol === "http:" &&
    url.hostname === "localhost" &&
    (mode === "development" || mode === "e2e");
  if (url.protocol !== "https:" && !localTest)
    throw new Error(
      `WXT_API_BASE must be an https:// address for a ${mode} build (got ${url.origin}).`,
    );
  return url.origin;
}
