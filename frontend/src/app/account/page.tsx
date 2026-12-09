import type { Metadata } from "next";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ChangePasswordForm } from "@/features/auth/password-forms";
import { sessionGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Profile } from "@/types/account";

import { ResendVerification } from "./resend-verification";

export const metadata: Metadata = { title: "My account", robots: { index: false } };

export default async function AccountPage() {
  const profile = (await sessionGet<Profile>(endpoints.auth.me)).data;
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Profile</h1>
      <Card>
        <CardHeader>
          <CardTitle>Personal details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">Name</dt>
              <dd className="font-medium">{profile.full_name}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Mobile</dt>
              <dd className="font-medium">+91 {profile.mobile}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Email</dt>
              <dd className="flex flex-wrap items-center gap-2 font-medium">
                {profile.email}
                {profile.email_verified ? (
                  <span className="text-xs font-normal text-emerald-700 dark:text-emerald-400">Verified</span>
                ) : (
                  <ResendVerification />
                )}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Marketing messages</dt>
              <dd className="font-medium">{profile.marketing_consent ? "Subscribed" : "Not subscribed"}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Change password</CardTitle>
        </CardHeader>
        <CardContent>
          <ChangePasswordForm />
        </CardContent>
      </Card>
    </>
  );
}
