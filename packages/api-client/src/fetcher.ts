// The ONE place the web app talks to the API: cookies, the CSRF header and the error shape live here only.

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
  return (response.status === 204 ? undefined : await response.json()) as T;
}
