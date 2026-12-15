export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type ValidationIssue = { loc?: (string | number)[]; msg?: string };

/** Turns the API's error body into one readable sentence. Validation errors (422) arrive as a list. */
export function errorMessage(data: unknown, fallback: string, status = 400): string {
  if (!data || typeof data !== "object") return fallback;
  const { detail, request_id } = data as { detail?: unknown; request_id?: string };
  let msg = fallback;
  if (typeof detail === "string") msg = detail;
  else if (Array.isArray(detail) && detail.length) {
    msg = (detail as ValidationIssue[])
      .map((d) => {
        const field = (d.loc ?? []).filter((p) => p !== "body" && typeof p === "string").join(".");
        const text = (d.msg ?? "is invalid").replace(/^Value error, /, "");
        return field ? `${field.replace(/_/g, " ")}: ${text}` : text;
      })
      .join("; ");
  }
  // Server faults carry an id the admin can find in the logs.
  return status >= 500 && request_id && !msg.includes(request_id) ? `${msg} (error id ${request_id})` : msg;
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)marches_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken();
  const res = await fetch(`/api${path}`, { method, headers, body: payload, credentials: "same-origin" });
  if (!res.ok) {
    let msg = res.statusText || `Request failed (${res.status})`;
    try {
      msg = errorMessage(await res.json(), msg, res.status);
    } catch {
      /* not JSON, e.g. a proxy error page */
      if (res.status === 502 || res.status === 503 || res.status === 504)
        msg = "Marches is restarting or unreachable. Try again in a moment.";
    }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T>(p: string, b?: unknown) => request<T>("PUT", p, b ?? {}),
  patch: <T>(p: string, b?: unknown) => request<T>("PATCH", p, b ?? {}),
  del: <T = void>(p: string) => request<T>("DELETE", p),
  upload: <T>(p: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<T>("POST", p, fd);
  },
};

export const mediaUrl = (id: string) => `/api/media/${id}`;
