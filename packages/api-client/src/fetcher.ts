// All API calls go through here: cookies, the CSRF header and error parsing.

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

export async function apiFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = csrfToken();
  if (token && init.method && init.method !== "GET") headers.set("X-CSRF-Token", token);
  const response = await fetch(url, { ...init, headers, credentials: "include" });
  if (!response.ok) {
    // The body may be our error shape, FastAPI's default {"detail": ...}, or not JSON at all.
    const body = (await response.json().catch(() => null)) as Partial<ApiErrorBody> | null;
    throw new ApiError(response.status, body?.error?.code ?? "unknown_error", body?.error?.details);
  }
  // 202 and 204 answers may carry no body at all.
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}
