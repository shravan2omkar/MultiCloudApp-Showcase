const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

let csrfToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(message: string, status: number, code = "error", details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface ApiFetchOptions extends Omit<RequestInit, "body"> {
  json?: unknown;
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { json, headers, method, ...rest } = options;
  const finalMethod = (method ?? (json !== undefined ? "POST" : "GET")).toUpperCase();
  const requestHeaders = new Headers(headers);
  requestHeaders.set("Accept", "application/json");
  if (json !== undefined) {
    requestHeaders.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(finalMethod) && csrfToken) {
    requestHeaders.set("X-CSRF-Token", csrfToken);
  }

  let response: Response;
  try {
    response = await fetch(apiUrl(path), {
      ...rest,
      method: finalMethod,
      headers: requestHeaders,
      credentials: "include",
      body: json !== undefined ? JSON.stringify(json) : undefined,
    });
  } catch {
    throw new ApiError(
      "Could not reach the MultiCloud API. Check your connection and try again.",
      0,
      "network_error",
    );
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const envelope = (payload ?? {}) as {
      error?: { code?: string; message?: string; details?: unknown };
    };
    const code = envelope.error?.code ?? "request_failed";
    const message = envelope.error?.message ?? `Request failed with HTTP ${response.status}.`;
    if (response.status === 401 && path !== "/api/auth/me" && unauthorizedHandler) {
      unauthorizedHandler();
    }
    throw new ApiError(message, response.status, code, envelope.error?.details ?? null);
  }

  return payload as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

export function errorCode(error: unknown): string {
  return error instanceof ApiError ? error.code : "unknown_error";
}
