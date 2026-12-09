import type { Metadata } from "next";
import Link from "next/link";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Faq } from "@/types/account";

export const metadata: Metadata = { title: "Frequently asked questions" };
export const revalidate = 3600;

/** FAQ answers are authored by staff in Desk; strip tags and render as text. */
function toParagraphs(html: string): string[] {
  return html
    .replace(/<\/(p|li|div)>/gi, "\n")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<[^>]*>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

export default async function FaqPage() {
  const faqs = (await publicGet<Faq[]>(endpoints.content.faqs, undefined, { revalidate: 3600, tags: ["faq"] })).data;
  const groups = faqs.reduce<Record<string, Faq[]>>((acc, f) => {
    (acc[f.category ?? "General"] ??= []).push(f);
    return acc;
  }, {});
  return (
    <div className="container-page max-w-3xl space-y-8 py-10">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Frequently asked questions</h1>
        <p className="mt-1 text-muted-foreground">
          Can&apos;t find an answer? <Link href="/contact" className="text-primary hover:underline">Contact us</Link>.
        </p>
      </div>
      {Object.entries(groups).map(([category, items]) => (
        <section key={category} className="space-y-2">
          <h2 className="text-lg font-semibold">{category}</h2>
          <Accordion type="single" collapsible className="rounded-xl border px-4">
            {items.map((f) => (
              <AccordionItem key={f.id} value={f.id}>
                <AccordionTrigger className="text-left">{f.question}</AccordionTrigger>
                <AccordionContent className="space-y-2 text-muted-foreground">
                  {toParagraphs(f.answer).map((p, i) => <p key={i}>{p}</p>)}
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </section>
      ))}
    </div>
  );
}
