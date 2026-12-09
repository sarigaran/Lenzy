export type LensType = "Spherical" | "Toric" | "Multifocal" | "Coloured" | "Plano Cosmetic";

export type ProductCard = {
  id: string;
  slug: string;
  name: string;
  brand: { name: string; slug: string };
  category: string;
  product_type: "Contact Lens" | "Lens Solution" | "Accessory";
  lens_type: LensType | null;
  replacement_schedule: string | null;
  pack_size: number | null;
  mrp: number;
  price: number;
  discount_pct: number;
  image: string | null;
  rating: number;
  review_count: number;
  in_stock: boolean;
  requires_prescription: boolean;
};

export type PowerOption = { value: number; label: string };

export type VariantOptions = {
  sph: PowerOption[];
  cyl: PowerOption[];
  axis: number[];
  add: PowerOption[];
  base_curve: number[];
  diameter: number[];
  color: string[];
  variant_count: number;
};

export type ProductDetail = Omit<ProductCard, "brand"> & {
  brand: { name: string; slug: string; logo: string | null };
  images: { url: string; alt: string }[];
  short_description: string | null;
  description: string | null;
  specification: Record<string, string | number> | null;
  options: VariantOptions;
  seo: { title: string; description: string | null };
  declarations: {
    manufacturer: string | null;
    manufacturer_address: string | null;
    importer: string | null;
    importer_address: string | null;
    country_of_origin: string | null;
    device_license_no: string | null;
    net_quantity: string | null;
    mrp_inclusive_of_taxes: number;
  };
  related: ProductCard[];
};

export type VariantOffer = {
  variant: string;
  sku: string;
  mrp: number;
  price: number;
  in_stock: boolean;
  eta_days: number | null;
  max_qty: number;
};

export type FacetValue = { value: string | number; label?: string; count: number };

export type Facets = {
  brands: FacetValue[];
  lens_types: FacetValue[];
  replacement_schedules: FacetValue[];
  base_curves: FacetValue[];
  diameters: FacetValue[];
  price: { min: number; max: number };
  in_stock: number;
};

export type Brand = {
  name: string;
  slug: string;
  logo: string | null;
  country_of_origin?: string | null;
  product_count?: number;
  description?: string | null;
  manufacturer?: string | null;
};

export type CategoryNode = {
  name: string;
  slug: string;
  image: string | null;
  product_count: number;
  children: CategoryNode[];
};

export type HomeFeed = {
  featured: ProductCard[];
  new_arrivals: ProductCard[];
  top_rated: ProductCard[];
  brands: Brand[];
  categories: CategoryNode[];
};

export type Review = {
  id: string;
  rating: number;
  title: string | null;
  body: string | null;
  author: string;
  verified_purchase: boolean;
  date: string;
};

export type LensParams = {
  sph?: number;
  cyl?: number;
  axis?: number;
  add?: number;
  bc?: number;
  dia?: number;
  color?: string;
};
