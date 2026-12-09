import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthCard } from "@/features/auth/auth-card";
import { LoginForm } from "@/features/auth/login-form";

export const metadata: Metadata = { title: "Log in", robots: { index: false } };

export default function LoginPage() {
  return (
    <AuthCard title="Welcome back" description="Log in with your email or mobile number.">
      <Suspense>
        <LoginForm />
      </Suspense>
    </AuthCard>
  );
}
