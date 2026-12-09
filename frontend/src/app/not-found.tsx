import { SearchX } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="container-page py-16">
      <EmptyState
        icon={SearchX}
        title="We couldn't find that page"
        description="The product may have been discontinued or the link is incorrect."
        action={<Button asChild><Link href="/products">Browse lenses</Link></Button>}
      />
    </div>
  );
}
