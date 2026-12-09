import "server-only";

import { cookies } from "next/headers";

import { COOKIE, serverEnv } from "@/lib/env.server";
import type { ApiEnvelope } from "@/types/api";

import { parseFrappeError } from "./frappe-errors";

export class FrappeError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | undefined | null | string[]>;

export function frappeHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra);
  headers.set("Accept", "application/json");
  if (serverEnv.frappeSite) headers.set("X-Frappe-Site-Name", serverEnv.frappeSite);
  return headers;
}

export function methodUrl(method: string, params?: Params): string {
  const url = new URL(`${serverEnv.frappeUrl}/api/method/${method}`);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === "") continue;
      url.searchParams.set(key, Array.isArray(value) ? value.join(",") : String(value));
    }
  }
  return url.toString();
}

async function unwrap<T>(res: Response): Promise<ApiEnvelope<T>> {
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const err = parseFrappeError(res.status, body);
    throw new FrappeError(err.code, err.message, err.status);
  }
  return (body?.message ?? { data: null }) as ApiEnvelope<T>;
}

/** Public, cacheable read (catalogue). Never sends the user's session. */
export async function publicGet<T>(
  method: string,
  params?: Params,
  cache: { revalidate?: number; tags?: string[] } = {},
): Promise<ApiEnvelope<T>> {
  const res = await fetch(methodUrl(method, params), {
    headers: frappeHeaders(),
    next: { revalidate: cache.revalidate ?? 300, tags: cache.tags ?? [] },
  });
  return unwrap<T>(res);
}

/** Per-user read in Server Components (never cached). */
export async function sessionGet<T>(method: string, params?: Params): Promise<ApiEnvelope<T>> {
  const jar = await cookies();
  const sid = jar.get(COOKIE.sid)?.value;
  const headers = frappeHeaders();
  if (sid) headers.set("Cookie", `sid=${sid}`);
  const res = await fetch(methodUrl(method, params), { headers, cache: "no-store" });
  return unwrap<T>(res);
}

/** Returns null instead of throwing for 404s (used by pages that call notFound()). */
export async function orNull<T>(promise: Promise<T>): Promise<T | null> {
  try {
    return await promise;
  } catch (e) {
    if (e instanceof FrappeError && e.status === 404) return null;
    throw e;
  }
}
