import type { Metadata } from "next";

import { RxEditor } from "@/features/prescriptions/rx-editor";

export const metadata: Metadata = { title: "Upload prescription", robots: { index: false } };

export default async function NewPrescriptionPage({ searchParams }: PageProps<"/account/prescriptions/new">) {
  const sp = await searchParams;
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
  const order = one(sp.order);
  return (
    <>
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Upload prescription</h1>
        {order && <p className="text-sm text-muted-foreground">For order {order}. We&apos;ll verify it and then ship your lenses.</p>}
      </div>
      <RxEditor order={order} next={one(sp.next)} />
    </>
  );
}
