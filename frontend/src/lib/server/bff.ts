import "server-only";

import { NextResponse, type NextRequest } from "next/server";

import { COOKIE, serverEnv } from "@/lib/env.server";
import { parseFrappeError } from "@/services/frappe-errors";

const SESSION_MAX_AGE = 60 * 60 * 24 * 7; // matches Frappe Website User session expiry

/** Same-origin check for state-changing requests (CSRF defence for browser -> Next). */
export function isSameOrigin(req: NextRequest): boolean {
  const origin = req.headers.get("origin");
  if (!origin) {
    // Browsers always send Origin on cross-site POST; a missing Origin on POST is treated as untrusted
    // unless the Sec-Fetch-Site header confirms same-origin.
    return req.headers.get("sec-fetch-site") === "same-origin";
  }
  const allowed = new Set([req.nextUrl.origin]);
  if (process.env.NEXT_PUBLIC_SITE_URL) allowed.add(new URL(process.env.NEXT_PUBLIC_SITE_URL).origin);
  if (allowed.has(origin)) return true;
  // Accept when Origin matches the Host the browser actually hit (e.g. lens.localhost:3000 in dev,
  // where Next resolves nextUrl to localhost). Prefer the proxy-supplied host when present.
  const host = req.headers.get("x-forwarded-host")?.split(",")[0]?.trim() || req.headers.get("host");
  if (!host) return false;
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}

export function clientIp(req: NextRequest): string | undefined {
  return req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || req.headers.get("x-real-ip") || undefined;
}

export function errorResponse(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message, status } }, { status });
}

export async function frappeErrorResponse(res: Response) {
  const body = await res.json().catch(() => null);
  const err = parseFrappeError(res.status, body);
  return errorResponse(err.status, err.code, err.message);
}

/** Pull the `sid` value Frappe set on login. */
export function extractSid(res: Response): string | null {
  for (const cookie of res.headers.getSetCookie()) {
    const match = /^sid=([^;]+)/.exec(cookie);
    if (match && match[1] !== "Guest") return match[1];
  }
  return null;
}

export function setSessionCookies(response: NextResponse, sid: string, csrf: string) {
  const base = { sameSite: "lax" as const, secure: serverEnv.secureCookies, path: "/", maxAge: SESSION_MAX_AGE };
  response.cookies.set(COOKIE.sid, sid, { ...base, httpOnly: true });
  response.cookies.set(COOKIE.csrf, csrf, { ...base, httpOnly: true });
  // UI hint only (no secret): lets client components know a session exists
  response.cookies.set(COOKIE.auth, "1", { ...base, httpOnly: false });
}

export function clearSessionCookies(response: NextResponse) {
  for (const name of Object.values(COOKIE)) response.cookies.delete(name);
}

export function forwardHeaders(req: NextRequest, withSession: boolean): Headers {
  const headers = new Headers({ Accept: "application/json" });
  if (serverEnv.frappeSite) headers.set("X-Frappe-Site-Name", serverEnv.frappeSite);
  const ip = clientIp(req);
  if (ip) headers.set("X-Forwarded-For", ip);
  const ua = req.headers.get("user-agent");
  if (ua) headers.set("User-Agent", ua);
  if (withSession) {
    const sid = req.cookies.get(COOKIE.sid)?.value;
    const csrf = req.cookies.get(COOKIE.csrf)?.value;
    if (sid) headers.set("Cookie", `sid=${sid}`);
    if (csrf) headers.set("X-Frappe-CSRF-Token", csrf);
  }
  return headers;
}
