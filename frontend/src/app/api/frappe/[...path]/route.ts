import { NextResponse, type NextRequest } from "next/server";

import { serverEnv } from "@/lib/env.server";
import { clearSessionCookies, errorResponse, forwardHeaders, frappeErrorResponse, isSameOrigin } from "@/lib/server/bff";

/**
 * BFF proxy: browser -> Next -> Frappe. Only curated storefront methods are forwarded.
 * Staff (admin.*), webhooks and auth (handled by /api/auth) are never reachable from here.
 */
const ALLOWED_METHOD = /^lens_commerce\.api\.v1\.([a-z_]+)\.([a-z_]+)$/;
const BLOCKED_MODULES = new Set(["admin", "webhooks", "system"]);
const AUTH_ROUTE_ONLY = new Set(["login", "logout", "register"]);
const MAX_BODY_BYTES = 64 * 1024;

type Ctx = { params: Promise<{ path: string[] }> };

async function forward(req: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  const method = path.join("/");
  const match = ALLOWED_METHOD.exec(method);
  if (!match || BLOCKED_MODULES.has(match[1]) || (match[1] === "auth" && AUTH_ROUTE_ONLY.has(match[2]))) {
    return errorResponse(404, "not_found", "Not found");
  }

  const isWrite = req.method !== "GET";
  if (isWrite && !isSameOrigin(req)) {
    return errorResponse(403, "forbidden", "Cross-site request blocked");
  }

  const target = new URL(`${serverEnv.frappeUrl}/api/method/${method}`);
  req.nextUrl.searchParams.forEach((value, key) => target.searchParams.set(key, value));

  const headers = forwardHeaders(req, true);
  let body: string | undefined;
  if (isWrite) {
    body = await req.text();
    if (body.length > MAX_BODY_BYTES) return errorResponse(413, "payload_too_large", "Request too large");
    headers.set("Content-Type", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(target, { method: req.method, headers, body, cache: "no-store", redirect: "manual" });
  } catch {
    return errorResponse(502, "upstream_unavailable", "Service temporarily unavailable");
  }

  // Frappe resets the cookie to sid=Guest when the session has expired; treat that as logged out.
  const sessionExpired =
    req.cookies.has("lc_sid") && res.headers.getSetCookie().some((c) => c.startsWith("sid=Guest"));

  if (!res.ok) {
    if (sessionExpired && res.status === 403) {
      const response = errorResponse(401, "unauthenticated", "Your session has expired. Please log in again.");
      clearSessionCookies(response);
      return response;
    }
    const response = await frappeErrorResponse(res);
    if (res.status === 401) clearSessionCookies(response);
    return response;
  }

  const payload = await res.json().catch(() => null);
  return NextResponse.json(payload?.message ?? { data: null }, {
    headers: { "Cache-Control": "private, no-store" },
  });
}

export const GET = forward;
export const POST = forward;
