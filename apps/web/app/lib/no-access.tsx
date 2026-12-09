import { ApiError } from "@careeros/api-client";

/** A 403 answer: trying again will not help, so screens say this instead of offering a retry. */
export function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

export function NoAccess() {
  return <p role="alert">You don't have access to this.</p>;
}
