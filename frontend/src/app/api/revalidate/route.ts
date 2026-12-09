import { timingSafeEqual } from "node:crypto";

import { revalidateTag } from "next/cache";
import { NextResponse, type NextRequest } from "next/server";

import { serverEnv } from "@/lib/env.server";

/** Called by Frappe (services/storefront.py) when catalogue data changes. */
const TAG_PATTERN = /^(products|brands|categories|home|(product|brand):[a-z0-9-]{1,140})$/;

function secretMatches(given: string | null): boolean {
  const expected = serverEnv.revalidateSecret;
  if (!expected || !given) return false;
  const a = Buffer.from(given);
  const b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

export async function POST(req: NextRequest) {
  if (!secretMatches(req.headers.get("x-revalidate-secret"))) {
    return NextResponse.json({ error: { code: "forbidden", message: "Forbidden", status: 403 } }, { status: 403 });
  }
  const body = (await req.json().catch(() => null)) as { tags?: unknown } | null;
  const tags = Array.isArray(body?.tags) ? body.tags.filter((t): t is string => typeof t === "string") : [];
  const valid = tags.filter((t) => TAG_PATTERN.test(t)).slice(0, 20);
  for (const tag of valid) revalidateTag(tag, "max");
  return NextResponse.json({ data: { revalidated: valid } });
}
