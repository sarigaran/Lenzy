import { NextResponse, type NextRequest } from "next/server";

import { serverEnv } from "@/lib/env.server";
import { clearSessionCookies, errorResponse, forwardHeaders, frappeErrorResponse, isSameOrigin } from "@/lib/server/bff";

/**
 * BFF proxy: browser -> Next -> Frappe. Only curated storefront methods are forwarded.
 * Staff (admin.*), webhooks and auth (handled by /api/auth) are never reachable from here.
 */
const ALLOWED_METHOD = /^lens_commerce\.api\.v1\.([a-z_]+)\.([a-z_]+)$/;
const BLOCKED_MODULES = new Set(["admin", "webhooks", "system", "supplier"]);
const AUTH_ROUTE_ONLY = new Set(["login", "logout", "register"]);
const MAX_BODY_BYTES = 64 * 1024;
// multipart uploads (prescription file ≤ 5 MB + form fields); Frappe re-validates type and size
const UPLOAD_METHODS = new Set(["prescriptions.create", "prescriptions.update"]);
const MAX_UPLOAD_BYTES = 6 * 1024 * 1024;
// methods that answer with a file instead of JSON
const FILE_METHODS = new Set(["prescriptions.download"]);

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
  const fn = `${match[1]}.${match[2]}`;
  let body: string | ArrayBuffer | undefined;
  if (isWrite) {
    const contentType = req.headers.get("content-type") ?? "";
    if (contentType.startsWith("multipart/form-data")) {
      if (!UPLOAD_METHODS.has(fn)) return errorResponse(415, "unsupported_media_type", "File uploads are not accepted here");
      const declared = Number(req.headers.get("content-length") ?? 0);
      if (declared > MAX_UPLOAD_BYTES) return errorResponse(413, "payload_too_large", "The file is larger than 5 MB");
      body = await req.arrayBuffer();
      if (body.byteLength > MAX_UPLOAD_BYTES) return errorResponse(413, "payload_too_large", "The file is larger than 5 MB");
      headers.set("Content-Type", contentType); // keeps the multipart boundary
    } else {
      body = await req.text();
      if (body.length > MAX_BODY_BYTES) return errorResponse(413, "payload_too_large", "Request too large");
      headers.set("Content-Type", "application/json");
    }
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

  if (FILE_METHODS.has(fn)) {
    const type = res.headers.get("content-type") ?? "application/octet-stream";
    if (!/^(application\/pdf|image\/(png|jpeg))\b/.test(type)) {
      return errorResponse(502, "bad_upstream_response", "Unexpected file type");
    }
    return new NextResponse(res.body, {
      headers: {
        "Content-Type": type,
        "Content-Disposition": res.headers.get("content-disposition") ?? "inline",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'",
      },
    });
  }

  const payload = await res.json().catch(() => null);
  return NextResponse.json(payload?.message ?? { data: null }, {
    headers: { "Cache-Control": "private, no-store" },
  });
}

export const GET = forward;
export const POST = forward;
