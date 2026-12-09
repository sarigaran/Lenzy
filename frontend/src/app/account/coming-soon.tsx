import type { LucideIcon } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";

export function ComingSoon({ icon, title, description }: { icon: LucideIcon; title: string; description: string }) {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <EmptyState
        icon={icon}
        title={`${title} will appear here`}
        description={description}
        action={<Button asChild variant="outline"><Link href="/products">Browse lenses</Link></Button>}
      />
    </>
  );
}
