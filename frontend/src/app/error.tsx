"use client";

import { AlertTriangle } from "lucide-react";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";

export default function ErrorBoundary({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="container-page py-16">
      <EmptyState
        icon={AlertTriangle}
        title="Something went wrong"
        description="Please try again. If the problem continues, contact our support team."
        action={<Button onClick={reset}>Try again</Button>}
      />
    </div>
  );
}
