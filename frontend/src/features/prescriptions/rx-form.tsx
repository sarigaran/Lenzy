"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Copy, FileUp, Loader2, X } from "lucide-react";
import { useRef, useState } from "react";
import { Controller, useForm, useWatch, type Control } from "react-hook-form";
import { z } from "zod";

import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Prescription } from "@/types/commerce";

import { ADD_OPTIONS, AXIS_OPTIONS, CYL_OPTIONS, RELATIONS, RX_TYPES, SPH_OPTIONS, signed } from "./rx-options";

const MAX_FILE = 5 * 1024 * 1024;
const FILE_TYPES = ["application/pdf", "image/jpeg", "image/png"];
const NONE = "none";
const text = z.string().trim().max(140).optional().or(z.literal(""));
const power = z.string().optional();
const fit = (lo: number, hi: number, label: string) =>
  z
    .string()
    .trim()
    .optional()
    .refine((v) => !v || (Number(v) >= lo && Number(v) <= hi), `${label} must be ${lo}–${hi}`);

const eye = (label: string) =>
  z
    .object({ sph: power, cyl: power, axis: power, add: power, bc: fit(7, 10, "BC"), dia: fit(12, 16, "DIA") })
    .superRefine((v, ctx) => {
      const cyl = v.cyl && v.cyl !== NONE;
      const axis = v.axis && v.axis !== NONE;
      if (cyl && !axis) ctx.addIssue({ code: "custom", path: ["axis"], message: `${label}: choose the axis for CYL` });
      if (axis && !cyl) ctx.addIssue({ code: "custom", path: ["cyl"], message: `${label}: axis given without CYL` });
    });

const today = () => new Date().toISOString().slice(0, 10);

const schema = z.object({
  patient_name: z.string().trim().min(2, "Enter the patient's name").max(140),
  relation: z.enum(RELATIONS),
  prescription_type: z.enum(RX_TYPES),
  prescription_date: z
    .string()
    .min(1, "Enter the date on the prescription")
    .refine((d) => d <= today(), "The date cannot be in the future"),
  expiry_date: z.string().optional(),
  prescriber_name: text,
  prescriber_registration_no: text,
  clinic_name: text,
  od: eye("Right eye"),
  os: eye("Left eye"),
});

type Values = z.input<typeof schema>;
type EyeKey = "od" | "os";
const PARAMS = ["sph", "cyl", "axis", "add", "bc", "dia"] as const;

function toForm(rx?: Prescription): Values {
  const e = (side?: Prescription["od"]) =>
    Object.fromEntries(PARAMS.map((p) => [p, side?.[p] != null ? String(side[p]) : ""])) as Values["od"];
  return {
    patient_name: rx?.patient_name ?? "",
    relation: rx?.relation ?? "Self",
    prescription_type: rx?.prescription_type ?? "Contact Lens",
    prescription_date: rx?.prescription_date ?? "",
    expiry_date: rx?.expiry_date ?? "",
    prescriber_name: rx?.prescriber_name ?? "",
    prescriber_registration_no: rx?.prescriber_registration_no ?? "",
    clinic_name: rx?.clinic_name ?? "",
    od: e(rx?.od),
    os: e(rx?.os),
  };
}

function toFormData(values: Values, file: File | null, extra: Record<string, string>): FormData {
  const fd = new FormData();
  const put = (k: string, v: string | undefined) => fd.append(k, v && v !== NONE ? v : "");
  for (const k of [
    "patient_name",
    "relation",
    "prescription_type",
    "prescription_date",
    "expiry_date",
    "prescriber_name",
    "prescriber_registration_no",
    "clinic_name",
  ] as const) {
    put(k, values[k]);
  }
  for (const side of ["od", "os"] as const) for (const p of PARAMS) put(`${side}_${p}`, values[side][p]);
  for (const [k, v] of Object.entries(extra)) fd.append(k, v);
  if (file) fd.append("file", file, file.name);
  return fd;
}

function FieldError({ message }: { message?: string }) {
  return message ? <p className="text-xs text-destructive">{message}</p> : null;
}

function PowerSelect({
  control,
  name,
  label,
  options,
  format = signed,
}: {
  control: Control<Values>;
  name: `${EyeKey}.${"sph" | "cyl" | "axis" | "add"}`;
  label: string;
  options: number[];
  format?: (v: number) => string;
}) {
  const id = `rx-${name.replace(".", "-")}`;
  return (
    <div className="grid gap-1">
      <Label htmlFor={id} className="text-xs text-muted-foreground">{label}</Label>
      <Controller
        control={control}
        name={name}
        render={({ field, fieldState }) => (
          <Select value={field.value || NONE} onValueChange={field.onChange}>
            <SelectTrigger id={id} className="w-full tabular-nums" aria-invalid={!!fieldState.error}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent className="max-h-72">
              <SelectItem value={NONE}>–</SelectItem>
              {options.map((v) => (
                <SelectItem key={v} value={String(v)} className="tabular-nums">{format(v)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      />
    </div>
  );
}

type Props = {
  rx?: Prescription;
  /** attach to this order (Prescription Pending) once saved */
  order?: string;
  onSaved: (rx: Prescription) => void;
  onCancel?: () => void;
};

export function RxForm({ rx, order, onSaved, onCancel }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<"submit" | "draft">("submit");
  const fileInput = useRef<HTMLInputElement>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: toForm(rx) });
  const errors = form.formState.errors;
  const rxType = useWatch({ control: form.control, name: "prescription_type" });

  const pickFile = (f: File | undefined) => {
    setFileError(null);
    if (!f) return;
    if (!FILE_TYPES.includes(f.type)) return setFileError("Upload a PDF, JPG or PNG file");
    if (f.size > MAX_FILE) return setFileError("The file is larger than 5 MB");
    setFile(f);
  };

  const copyRight = () => {
    for (const p of PARAMS) form.setValue(`os.${p}`, form.getValues(`od.${p}`), { shouldDirty: true });
  };

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    const hasValues = (["od", "os"] as const).some((s) => {
      const v = values[s];
      return (v.sph && v.sph !== NONE) || (v.cyl && v.cyl !== NONE);
    });
    if (!hasValues && !file && !rx?.has_file) {
      setError("Upload a photo or PDF of your prescription, or enter the values for at least one eye.");
      return;
    }
    const submit = mode === "submit";
    try {
      let saved: Prescription;
      if (rx) {
        saved = (await api.upload<Prescription>(endpoints.prescriptions.update, toFormData(values, file, { prescription: rx.id }))).data;
        if (submit && saved.can_submit) {
          saved = (await api.post<Prescription>(endpoints.prescriptions.submit, { prescription: rx.id, order })).data;
        }
      } else {
        const extra: Record<string, string> = { submit: submit ? "1" : "0" };
        if (order && submit) extra.order = order;
        saved = (await api.upload<Prescription>(endpoints.prescriptions.create, toFormData(values, file, extra))).data;
      }
      onSaved(saved);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "We couldn't save your prescription. Please try again.");
    }
  });

  const text = (name: "patient_name" | "prescriber_name" | "prescriber_registration_no" | "clinic_name", label: string) => (
    <div className="grid gap-1.5">
      <Label htmlFor={`rx-${name}`}>{label}</Label>
      <Input id={`rx-${name}`} aria-invalid={!!errors[name]} {...form.register(name)} />
      <FieldError message={errors[name]?.message} />
    </div>
  );

  const eyeErrors = (side: EyeKey) =>
    Object.values(errors[side] ?? {})
      .map((e) => (e && typeof e === "object" && "message" in e ? (e.message as string) : null))
      .filter(Boolean);

  return (
    <form onSubmit={onSubmit} className="grid gap-6" noValidate>
      {error && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}

      <section className="grid gap-2">
        <h2 className="font-medium">Prescription file</h2>
        <p id="rx-file-help" className="text-sm text-muted-foreground">
          A clear photo or PDF of the prescription from your eye doctor (PDF, JPG or PNG, up to 5 MB). Only our optometrists can see it.
        </p>
        <input
          ref={fileInput}
          type="file"
          accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
          className="peer sr-only"
          id="rx-file"
          onChange={(e) => pickFile(e.target.files?.[0])}
          aria-describedby="rx-file-help"
        />
        {file ? (
          <div className="flex items-center gap-2 rounded-lg border p-3 text-sm">
            <FileUp className="size-4 text-primary" aria-hidden />
            <span className="min-w-0 flex-1 truncate">{file.name}</span>
            <span className="text-xs text-muted-foreground">{file.size < 1024 * 1024 ? `${Math.max(1, Math.round(file.size / 1024))} KB` : `${(file.size / 1024 / 1024).toFixed(1)} MB`}</span>
            <Button type="button" variant="ghost" size="icon" aria-label="Remove file" onClick={() => { setFile(null); if (fileInput.current) fileInput.current.value = ""; }}>
              <X />
            </Button>
          </div>
        ) : (
          // a native label opens the picker itself: no script needed, works on iOS/Safari and before hydration
          <label
            htmlFor="rx-file"
            className={cn(
              buttonVariants({ variant: "outline" }),
              "h-auto cursor-pointer justify-start py-4 peer-focus-visible:border-ring peer-focus-visible:ring-[3px] peer-focus-visible:ring-ring/50",
            )}
          >
            <FileUp /> {rx?.has_file ? "Replace the uploaded file" : "Choose a file"}
          </label>
        )}
        <FieldError message={fileError ?? undefined} />
      </section>

      <section className="grid gap-4">
        <h2 className="font-medium">Patient</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {text("patient_name", "Patient name")}
          <div className="grid gap-1.5">
            <Label htmlFor="rx-relation">Relation to you</Label>
            <Controller
              control={form.control}
              name="relation"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="rx-relation" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {RELATIONS.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
                  </SelectContent>
                </Select>
              )}
            />
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="grid gap-1.5">
            <Label htmlFor="rx-type">Prescription for</Label>
            <Controller
              control={form.control}
              name="prescription_type"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="rx-type" className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Contact Lens">Contact lenses</SelectItem>
                    <SelectItem value="Spectacle">Spectacles (glasses)</SelectItem>
                  </SelectContent>
                </Select>
              )}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="rx-date">Date on prescription</Label>
            <Input id="rx-date" type="date" max={today()} aria-invalid={!!errors.prescription_date} {...form.register("prescription_date")} />
            <FieldError message={errors.prescription_date?.message} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="rx-expiry">Valid until (optional)</Label>
            <Input id="rx-expiry" type="date" {...form.register("expiry_date")} />
          </div>
        </div>
        {rxType === "Spectacle" && (
          <p className="rounded-md bg-amber-50 p-3 text-xs text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
            Glasses prescriptions are not the same as contact lens powers. Our optometrist may ask for a contact lens prescription.
          </p>
        )}
      </section>

      <section className="grid gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-medium">Lens powers <span className="font-normal text-muted-foreground">(optional if you uploaded a file)</span></h2>
          <Button type="button" variant="ghost" size="sm" onClick={copyRight}><Copy /> Same for left eye</Button>
        </div>
        {(["od", "os"] as const).map((side) => (
          <fieldset key={side} className="grid gap-2 rounded-lg border p-3">
            <legend className="px-1 text-sm font-medium">{side === "od" ? "Right eye (OD)" : "Left eye (OS)"}</legend>
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
              <PowerSelect control={form.control} name={`${side}.sph`} label="SPH" options={SPH_OPTIONS} />
              <PowerSelect control={form.control} name={`${side}.cyl`} label="CYL" options={CYL_OPTIONS} />
              <PowerSelect control={form.control} name={`${side}.axis`} label="AXIS" options={AXIS_OPTIONS} format={(v) => `${v}°`} />
              <PowerSelect control={form.control} name={`${side}.add`} label="ADD" options={ADD_OPTIONS} />
              <div className="grid gap-1">
                <Label htmlFor={`rx-${side}-bc`} className="text-xs text-muted-foreground">BC</Label>
                <Input id={`rx-${side}-bc`} inputMode="decimal" placeholder="8.6" {...form.register(`${side}.bc`)} />
              </div>
              <div className="grid gap-1">
                <Label htmlFor={`rx-${side}-dia`} className="text-xs text-muted-foreground">DIA</Label>
                <Input id={`rx-${side}-dia`} inputMode="decimal" placeholder="14.2" {...form.register(`${side}.dia`)} />
              </div>
            </div>
            {eyeErrors(side).map((m) => <FieldError key={m} message={m ?? undefined} />)}
          </fieldset>
        ))}
      </section>

      <section className="grid gap-4">
        <h2 className="font-medium">Prescriber <span className="font-normal text-muted-foreground">(as printed on the prescription)</span></h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {text("prescriber_name", "Doctor / optometrist")}
          {text("prescriber_registration_no", "Registration no.")}
          {text("clinic_name", "Clinic / hospital")}
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={form.formState.isSubmitting} onClick={() => setMode("submit")}>
          {form.formState.isSubmitting && mode === "submit" && <Loader2 className="animate-spin" />}
          Submit for verification
        </Button>
        {!order && (
          <Button type="submit" variant="outline" disabled={form.formState.isSubmitting} onClick={() => setMode("draft")}>
            {form.formState.isSubmitting && mode === "draft" && <Loader2 className="animate-spin" />}
            Save as draft
          </Button>
        )}
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}
