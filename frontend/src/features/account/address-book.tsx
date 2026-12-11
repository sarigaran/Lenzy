"use client";

import { useQueryClient } from "@tanstack/react-query";
import { MapPin, Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/common/empty-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { queryKeys } from "@/lib/query-keys";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Address } from "@/types/commerce";

import { AddressForm, formatAddressLines } from "./address-form";
import { useAddresses } from "./use-addresses";

export function AddressBook() {
  const qc = useQueryClient();
  const { data: addresses, isLoading } = useAddresses();
  const [editing, setEditing] = useState<Address | "new" | null>(null);

  const refresh = () => qc.invalidateQueries({ queryKey: queryKeys.addresses });
  const run = async (method: string, address: string, done: string) => {
    try {
      await api.post(method, { address });
      toast.success(done);
      refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Something went wrong");
    }
  };

  if (isLoading) return <Skeleton className="h-40 w-full" />;

  if (editing) {
    return (
      <Card>
        <CardHeader><CardTitle>{editing === "new" ? "Add a new address" : "Edit address"}</CardTitle></CardHeader>
        <CardContent>
          <AddressForm
            address={editing === "new" ? undefined : editing}
            onCancel={() => setEditing(null)}
            onSaved={() => {
              toast.success("Address saved");
              setEditing(null);
              refresh();
            }}
          />
        </CardContent>
      </Card>
    );
  }

  if (!addresses?.length) {
    return (
      <EmptyState
        icon={MapPin}
        title="No saved addresses"
        description="Save a delivery address for faster checkout."
        action={<Button onClick={() => setEditing("new")}><Plus /> Add address</Button>}
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        {addresses.map((a) => (
          <Card key={a.id}>
            <CardContent className="space-y-3 pt-6 text-sm">
              <div className="flex items-center gap-2">
                <p className="font-medium">{a.full_name}</p>
                <Badge variant="secondary">{a.label}</Badge>
                {a.is_default && <Badge>Default</Badge>}
              </div>
              <div className="text-muted-foreground">
                {formatAddressLines(a).map((l) => <p key={l}>{l}</p>)}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setEditing(a)}>Edit</Button>
                {!a.is_default && (
                  <Button size="sm" variant="ghost" onClick={() => run(endpoints.account.setDefaultAddress, a.id, "Default address updated")}>
                    Make default
                  </Button>
                )}
                <Button size="sm" variant="ghost" className="text-destructive" onClick={() => run(endpoints.account.deleteAddress, a.id, "Address removed")}>
                  Remove
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
      <Button variant="outline" onClick={() => setEditing("new")}><Plus /> Add address</Button>
    </div>
  );
}
