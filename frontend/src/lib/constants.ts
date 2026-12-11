export const STORE_NAME = process.env.NEXT_PUBLIC_STORE_NAME ?? "Lens Commerce";

export const NAV_CATEGORIES = [
  { label: "Daily", slug: "daily-disposable" },
  { label: "Monthly", slug: "monthly" },
  { label: "Toric", slug: "toric" },
  { label: "Multifocal", slug: "multifocal" },
  { label: "Coloured", slug: "coloured" },
  { label: "Solutions & Care", slug: "solutions-care" },
] as const;

export const SORT_OPTIONS = [
  { value: "popular", label: "Most popular" },
  { value: "price_asc", label: "Price: low to high" },
  { value: "price_desc", label: "Price: high to low" },
  { value: "newest", label: "Newest" },
  { value: "rating", label: "Top rated" },
] as const;

export const PAGE_SIZE = 24;

export const INDIAN_STATES = [
  "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
  "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
  "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
  "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
  "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
  "West Bengal",
] as const;
