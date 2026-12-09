import "server-only";

function required(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`Missing required environment variable ${name}`);
  return value;
}

export const serverEnv = {
  frappeUrl: required("FRAPPE_INTERNAL_URL").replace(/\/$/, ""),
  frappeSite: process.env.FRAPPE_SITE_NAME ?? "",
  revalidateSecret: process.env.REVALIDATE_SECRET ?? "",
  secureCookies: process.env.SESSION_COOKIE_SECURE === "true",
};

export const COOKIE = {
  sid: "lc_sid",
  csrf: "lc_csrf",
  auth: "lc_auth",
} as const;
