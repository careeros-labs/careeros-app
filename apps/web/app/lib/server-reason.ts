import { ApiError } from "@careeros/api-client";

// The list reloads after a clash, so the screen already shows the latest when this is read.
export const CHANGED_ELSEWHERE =
  "This changed in another tab or device. The latest is shown now; check it and try again.";

/** The server's own reason for a refused field (a 422), a version clash (409), else the fallback. */
export function serverReason(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.code === "conflict") return CHANGED_ELSEWHERE;
  if (error instanceof ApiError && error.code === "validation_failed") {
    const fields = (error.details as { fields?: { msg?: string }[] } | undefined)?.fields;
    if (fields?.[0]?.msg) return fields[0].msg;
  }
  return fallback;
}
