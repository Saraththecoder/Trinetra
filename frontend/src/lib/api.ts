const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");

export class ApiError extends Error {
  code: string;
  requestId: string;
  status: number;
  details: {
    row?: number;
    field?: string;
    message?: string;
    msg?: string;
    loc?: (string | number)[];
  }[];

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string,
    details: {
      row?: number;
      field?: string;
      message?: string;
      msg?: string;
      loc?: (string | number)[];
    }[] = [],
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

async function parseError(resp: Response): Promise<ApiError> {
  try {
    const body = await resp.json();
    const err = body?.error;
    return new ApiError(
      resp.status,
      err?.code ?? `HTTP_${resp.status}`,
      err?.message ?? resp.statusText,
      body?.request_id ?? resp.headers.get("X-Request-Id") ?? "",
      Array.isArray(err?.details) ? err.details : [],
    );
  } catch {
    return new ApiError(
      resp.status,
      `HTTP_${resp.status}`,
      resp.statusText || "Request failed",
      resp.headers.get("X-Request-Id") ?? "",
    );
  }
}

export async function apiFetch<T>(
  path: string,
  token: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    throw await parseError(resp);
  }
  return (await resp.json()) as T;
}

export async function apiFetchText(path: string, token: string): Promise<string> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) {
    throw await parseError(resp);
  }
  return await resp.text();
}
