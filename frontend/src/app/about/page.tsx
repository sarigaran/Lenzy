import { BadgeCheck, Stethoscope, Truck } from "lucide-react";
import type { Metadata } from "next";

import { STORE_NAME } from "@/lib/constants";

export const metadata: Metadata = { title: "About us" };

const POINTS = [
  { icon: BadgeCheck, title: "Licensed supply chain", text: "We buy only from licensed importers and distributors and track every batch from receipt to delivery." },
  { icon: Stethoscope, title: "Clinically careful", text: "Prescriptions are checked by qualified optometrists before lenses are dispatched." },
  { icon: Truck, title: "Fresh and fast", text: "Lenses are shipped with plenty of shelf life left, from our warehouse or directly from our partners." },
];

export default function AboutPage() {
  return (
    <div className="container-page max-w-4xl space-y-10 py-12">
      <div className="space-y-3">
        <h1 className="text-4xl font-semibold tracking-tight">About {STORE_NAME}</h1>
        <p className="text-lg text-muted-foreground">
          We make it simple and safe to buy contact lenses online in India, with genuine products, verified prescriptions and honest pricing.
        </p>
      </div>
      <div className="grid gap-5 sm:grid-cols-3">
        {POINTS.map(({ icon: Icon, title, text }) => (
          <div key={title} className="space-y-2 rounded-xl border p-5">
            <Icon className="size-6 text-primary" aria-hidden />
            <p className="font-semibold">{title}</p>
            <p className="text-sm text-muted-foreground">{text}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
