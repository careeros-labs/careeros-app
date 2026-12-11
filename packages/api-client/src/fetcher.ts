// All API calls go through here: cookies, the CSRF header and error parsing.

import { getGetMeUrl } from "./generated/api/identity/identity";

export type ApiErrorBody = { error: { code: string; message: string; details?: unknown } };

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly details?: unknown,
  ) {
    super(code);
  }
}

function csrfToken(): string | undefined {
  return document.cookie.match(/(?:^|; )__Host-csrf=([^;]+)/)?.[1];
}

async function send(url: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = csrfToken();
  if (token && init.method && init.method !== "GET") headers.set("X-CSRF-Token", token);
  return fetch(url, { ...init, headers, credentials: "include" });
}

async function errorOf(response: Response): Promise<ApiError> {
  // The body may be our error shape, FastAPI's default {"detail": ...}, or not JSON at all.
  const body = (await response.json().catch(() => null)) as Partial<ApiErrorBody> | null;
  return new ApiError(response.status, body?.error?.code ?? "unknown_error", body?.error?.details);
}

export async function apiFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  let response = await send(url, init);
  if (!response.ok) {
    const error = await errorOf(response);
    // An old CSRF cookie: /me hands out a fresh one, and the API refused the write before doing
    // anything, so sending it once more is safe. A second refusal is the answer.
    if (error.code !== "csrf_failed") throw error;
    const fresh = await send(getGetMeUrl(), {}).catch(() => null);
    if (!fresh?.ok) throw error;
    response = await send(url, init);
    if (!response.ok) throw await errorOf(response);
  }
  // 202 and 204 answers may carry no body at all.
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}
