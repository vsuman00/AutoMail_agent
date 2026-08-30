/**
 * Server-side client for the AutoMail FastAPI control plane.
 *
 * Used only from Server Components and Server Actions — the browser never talks
 * to FastAPI directly, so the API token (when one is configured) stays on the
 * Next.js server. In dev with no token configured, the backend leaves localhost
 * open and the header is simply omitted.
 */

const API_URL = (process.env.AUTOMAIL_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const API_TOKEN = process.env.AUTOMAIL_API_TOKEN ?? "";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function authHeaders(): HeadersInit {
  return API_TOKEN ? { "x-automail-token": API_TOKEN } : {};
}

async function errorDetail(res: Response): Promise<string> {
  try {
    const body: unknown = await res.json();
    if (body && typeof body === "object" && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
      return JSON.stringify(detail);
    }
    return JSON.stringify(body);
  } catch {
    return res.statusText || `HTTP ${res.status}`;
  }
}

export async function apiGet<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      cache: "no-store",
      headers: authHeaders(),
    });
  } catch {
    throw new ApiError(
      0,
      `AutoMail API unreachable at ${API_URL} — start the backend with \`make dev\`.`,
    );
  }
  if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
  return (await res.json()) as T;
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { "content-type": "application/json", ...authHeaders() },
      body: body === undefined ? null : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      0,
      `AutoMail API unreachable at ${API_URL} — start the backend with \`make dev\`.`,
    );
  }
  if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
  return (await res.json()) as T;
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: "PATCH",
      headers: { "content-type": "application/json", ...authHeaders() },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(
      0,
      `AutoMail API unreachable at ${API_URL} — start the backend with \`make dev\`.`,
    );
  }
  if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
  return (await res.json()) as T;
}

export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file, file.name);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: authHeaders(), // no content-type: fetch sets the multipart boundary
      body: form,
    });
  } catch {
    throw new ApiError(
      0,
      `AutoMail API unreachable at ${API_URL} — start the backend with \`make dev\`.`,
    );
  }
  if (!res.ok) throw new ApiError(res.status, await errorDetail(res));
  return (await res.json()) as T;
}
