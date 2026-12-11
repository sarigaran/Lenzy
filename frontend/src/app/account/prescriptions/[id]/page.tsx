import type { Metadata } from "next";

import { RxEditor } from "@/features/prescriptions/rx-editor";

export const metadata: Metadata = { title: "Edit prescription", robots: { index: false } };

export default async function EditPrescriptionPage({ params, searchParams }: PageProps<"/account/prescriptions/[id]">) {
  const { id } = await params;
  const order = (await searchParams).order;
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Edit prescription</h1>
      <RxEditor id={id} order={typeof order === "string" ? order : undefined} />
    </>
  );
}
