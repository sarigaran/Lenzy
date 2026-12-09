import { z } from "zod";

export const mobileSchema = z
  .string()
  .trim()
  .transform((v) => v.replace(/\D/g, "").replace(/^(91|0)(?=\d{10}$)/, ""))
  .refine((v) => /^[6-9]\d{9}$/.test(v), "Enter a valid 10-digit Indian mobile number");

export const pincodeSchema = z.string().trim().regex(/^[1-9]\d{5}$/, "Enter a valid 6-digit pincode");

export const passwordSchema = z
  .string()
  .min(10, "Use at least 10 characters")
  .max(128, "Password is too long")
  .refine((v) => /[a-z]/i.test(v) && /\d/.test(v), "Use letters and numbers");

export const emailSchema = z.string().trim().toLowerCase().email("Enter a valid email address");

export function isAdult(dob: string, minAge = 18): boolean {
  const date = new Date(dob);
  if (Number.isNaN(date.getTime())) return false;
  const cutoff = new Date();
  cutoff.setFullYear(cutoff.getFullYear() - minAge);
  return date <= cutoff;
}
