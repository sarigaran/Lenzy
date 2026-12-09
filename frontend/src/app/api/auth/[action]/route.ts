import { NextResponse, type NextRequest } from "next/server";

import { serverEnv } from "@/lib/env.server";
import {
  clearSessionCookies,
  errorResponse,
  extractSid,
  forwardHeaders,
  frappeErrorResponse,
  isSameOrigin,
  setSessionCookies,
} from "@/lib/server/bff";
import { endpoints } from "@/services/endpoints";

/** Auth endpoints own the session cookies; Frappe's sid never reaches browser JavaScript. */

type Ctx = { params: Promise<{ action: string }> };

async function callFrappe(req: NextRequest, method: string, body: unknown, withSession = false) {
  const headers = forwardHeaders(req, withSession);
  headers.set("Content-Type", "application/json");
  return fetch(`${serverEnv.frappeUrl}/api/method/${method}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    cache: "no-store",
  });
}

async function login(req: NextRequest, usr: string, pwd: string) {
  const res = await callFrappe(req, endpoints.auth.login, { usr, pwd });
  if (!res.ok) return frappeErrorResponse(res);
  const payload = await res.json();
  const sid = extractSid(res);
  const data = payload?.message?.data;
  if (!sid || !data?.csrf_token) return errorResponse(502, "upstream_error", "Login failed. Please try again.");
  const response = NextResponse.json({ data: data.profile });
  setSessionCookies(response, sid, data.csrf_token);
  return response;
}

export async function POST(req: NextRequest, ctx: Ctx) {
  const { action } = await ctx.params;
  if (!isSameOrigin(req)) return errorResponse(403, "forbidden", "Cross-site request blocked");
  const body = (await req.json().catch(() => ({}))) as Record<string, unknown>;

  if (action === "login") {
    if (typeof body.usr !== "string" || typeof body.pwd !== "string") {
      return errorResponse(422, "validation_error", "Enter your email or mobile and password");
    }
    return login(req, body.usr, body.pwd);
  }

  if (action === "register") {
    const res = await callFrappe(req, endpoints.auth.register, body);
    if (!res.ok) return frappeErrorResponse(res);
    // Sign the new customer in straight away
    return login(req, String(body.email ?? ""), String(body.password ?? ""));
  }

  if (action === "logout") {
    await callFrappe(req, endpoints.auth.logout, {}, true).catch(() => null);
    const response = NextResponse.json({ data: { logged_out: true } });
    clearSessionCookies(response);
    return response;
  }

  return errorResponse(404, "not_found", "Not found");
}
