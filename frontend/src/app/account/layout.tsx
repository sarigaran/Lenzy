import Link from "next/link";
import { redirect } from "next/navigation";

import { FrappeError, sessionGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Profile } from "@/types/account";

import { AccountNav } from "./account-nav";

export const dynamic = "force-dynamic";

export default async function AccountLayout({ children }: LayoutProps<"/account">) {
  let profile: Profile;
  try {
    profile = (await sessionGet<Profile>(endpoints.auth.me)).data;
  } catch (e) {
    if (e instanceof FrappeError && (e.status === 401 || e.status === 403)) redirect("/login?next=/account");
    throw e;
  }
  return (
    <div className="container-page grid gap-8 py-8 lg:grid-cols-[220px_1fr]">
      <aside className="space-y-4">
        <div>
          <p className="font-semibold">{profile.full_name}</p>
          <p className="truncate text-sm text-muted-foreground">{profile.email}</p>
        </div>
        <AccountNav />
      </aside>
      <div className="min-w-0 space-y-6">
        {!profile.email_verified && (
          <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
            Please verify your email address. We sent a link to {profile.email}.{" "}
            <Link href="/account" className="underline">Resend from your profile.</Link>
          </p>
        )}
        {children}
      </div>
    </div>
  );
}
