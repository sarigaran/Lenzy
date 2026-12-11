import { Plus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { RxList } from "@/features/prescriptions/rx-list";

export const metadata: Metadata = { title: "Prescriptions", robots: { index: false } };

export default function PrescriptionsPage() {
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Prescriptions</h1>
          <p className="text-sm text-muted-foreground">Our optometrists verify each prescription before lenses ship.</p>
        </div>
        <Button asChild><Link href="/account/prescriptions/new"><Plus /> Upload prescription</Link></Button>
      </div>
      <RxList />
    </>
  );
}
