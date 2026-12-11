"use client";

import type { ApiEnvelope, ApiErrorBody } from "@/types/api";

/** Browser-side API client. All calls go through the Next.js BFF (/api/frappe), never to Frappe directly. */

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | undefined | null>;

function toQuery(params?: Params): string {
  if (!params) return "";
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

async function handle<T>(res: Response): Promise<ApiEnvelope<T>> {
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (body as ApiErrorBody | null)?.error;
    if (res.status === 401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("lc:unauthenticated"));
    }
    throw new ApiError(err?.code ?? "server_error", err?.message ?? "Something went wrong", res.status);
  }
  return body as ApiEnvelope<T>;
}

export const api = {
  async get<T>(method: string, params?: Params): Promise<ApiEnvelope<T>> {
    const res = await fetch(`/api/frappe/${method}${toQuery(params)}`, { credentials: "same-origin" });
    return handle<T>(res);
  },
  async post<T>(method: string, body?: Record<string, unknown>): Promise<ApiEnvelope<T>> {
    const res = await fetch(`/api/frappe/${method}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
    return handle<T>(res);
  },
  /** multipart/form-data (file uploads). The browser sets the boundary header itself. */
  async upload<T>(method: string, form: FormData): Promise<ApiEnvelope<T>> {
    const res = await fetch(`/api/frappe/${method}`, { method: "POST", credentials: "same-origin", body: form });
    return handle<T>(res);
  },
  async auth<T>(action: "login" | "logout" | "register", body?: Record<string, unknown>): Promise<ApiEnvelope<T>> {
    const res = await fetch(`/api/auth/${action}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    });
    return handle<T>(res);
  },
};
