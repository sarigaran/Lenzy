import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "@/features/auth/auth-card";
import { RegisterForm } from "@/features/auth/register-form";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { StoreInfo } from "@/types/account";

export const metadata: Metadata = { title: "Create account", robots: { index: false } };

export default async function RegisterPage() {
  // The consent records the exact policy version the customer saw
  const info = (await publicGet<StoreInfo>(endpoints.content.storeInfo, undefined, { revalidate: 60, tags: ["store"] })).data;
  return (
    <AuthCard title="Create your account" description="Save your prescriptions, track orders and reorder in seconds.">
      <Suspense>
        <RegisterForm privacyPolicyVersion={info.policies.privacy_policy_version} />
      </Suspense>
    </AuthCard>
  );
}
