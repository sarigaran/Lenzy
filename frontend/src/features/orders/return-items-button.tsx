"use client";

import { Loader2, Minus, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { formatDate } from "@/lib/format";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { OrderDetail } from "@/types/commerce";

const REASONS = ["Wrong Product", "Wrong Power Delivered", "Damaged in Transit", "Near or Past Expiry", "Defective", "Other"] as const;

export function ReturnItemsButton({ order }: { order: Pick<OrderDetail, "id" | "items" | "returnable" | "return_window_until"> }) {
  const router = useRouter();
  const lines = order.items.filter((i) => (order.returnable[i.id] ?? 0) > 0);
  const [open, setOpen] = useState(false);
  const [qty, setQty] = useState<Record<string, number>>({});
  const [reason, setReason] = useState<string>("");
  const [opened, setOpened] = useState(false);
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);

  const chosen = lines.filter((i) => (qty[i.id] ?? 0) > 0);
  const needsText = reason === "Other" && description.trim().length < 5;
  const step = (id: string, by: number, max: number) => setQty((q) => ({ ...q, [id]: Math.min(max, Math.max(0, (q[id] ?? 0) + by)) }));

  const submit = async () => {
    setSaving(true);
    try {
      await api.post(endpoints.returns.create, {
        order: order.id,
        reason_category: reason,
        description: description.trim() || undefined,
        items: JSON.stringify(chosen.map((i) => ({ item: i.id, qty: qty[i.id], condition: opened ? "Opened" : "Sealed" }))),
      });
      toast.success("Return requested. We'll confirm the pickup soon.");
      setOpen(false);
      setQty({});
      router.refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Couldn't request the return");
    } finally {
      setSaving(false);
    }
  };

  if (!lines.length) return null;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm">Return items</Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Return items from {order.id}</DialogTitle>
          <DialogDescription>
            {order.return_window_until ? `Returns are open until ${formatDate(order.return_window_until)}. ` : ""}
            Sealed boxes can be refunded in full after inspection.
          </DialogDescription>
        </DialogHeader>
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">What are you returning?</legend>
          {lines.map((i) => {
            const max = order.returnable[i.id];
            const n = qty[i.id] ?? 0;
            return (
              <div key={i.id} className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
                <span className="min-w-0">
                  <span className="font-medium">{i.product.name}</span>
                  {i.eye !== "N/A" && <span className="block text-xs text-muted-foreground">{i.eye === "Right" ? "Right eye" : "Left eye"} · up to {max}</span>}
                </span>
                <span className="flex items-center gap-2" role="group" aria-label={`Quantity of ${i.product.name} to return`}>
                  <Button type="button" variant="outline" size="icon" className="size-8" onClick={() => step(i.id, -1, max)} disabled={n === 0} aria-label="One less">
                    <Minus className="size-3.5" aria-hidden />
                  </Button>
                  <span className="w-5 text-center tabular-nums" aria-live="polite">{n}</span>
                  <Button type="button" variant="outline" size="icon" className="size-8" onClick={() => step(i.id, 1, max)} disabled={n >= max} aria-label="One more">
                    <Plus className="size-3.5" aria-hidden />
                  </Button>
                </span>
              </div>
            );
          })}
        </fieldset>
        <div className="space-y-2">
          <Label htmlFor="return-reason">Reason</Label>
          <Select value={reason} onValueChange={setReason}>
            <SelectTrigger id="return-reason" className="w-full"><SelectValue placeholder="Choose a reason" /></SelectTrigger>
            <SelectContent>
              {REASONS.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <div className="flex items-center justify-between gap-3">
          <Label htmlFor="return-opened" className="font-normal">I have opened the box</Label>
          <Switch id="return-opened" checked={opened} onCheckedChange={setOpened} />
        </div>
        <div className="space-y-2">
          <Label htmlFor="return-note">Details{reason === "Other" ? "" : " (optional)"}</Label>
          <Textarea id="return-note" maxLength={1000} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Tell us what went wrong" />
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)} disabled={saving}>Close</Button>
          <Button onClick={submit} disabled={saving || !chosen.length || !reason || needsText}>
            {saving && <Loader2 className="size-4 animate-spin" aria-hidden />}
            Request return
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
