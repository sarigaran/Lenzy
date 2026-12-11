export type Profile = {
  id: string;
  full_name: string;
  email: string;
  mobile: string;
  email_verified: boolean;
  marketing_consent: boolean;
  default_shipping_address: string | null;
  default_billing_address: string | null;
  cart_count?: number;
};

export type StoreInfo = {
  seller: {
    legal_name: string | null;
    address: string | null;
    gstin: string | null;
    state: string | null;
    medical_device_license_no: string | null;
  };
  grievance_officer: { name: string | null; email: string | null; phone: string | null };
  policies: { privacy_policy_version: string; return_window_days: number; rx_required_mode: string };
  shipping: {
    free_shipping_threshold: number;
    default_shipping_charge: number;
    cod_enabled: boolean;
    cod_charge: number;
    cod_max_order_value: number;
  };
};

export type Faq = { id: string; question: string; answer: string; category: string | null };

export type MyReview = {
  id: string;
  rating: number;
  title: string | null;
  body: string | null;
  status: "Pending" | "Approved" | "Rejected";
  date: string;
  product: { slug: string; name: string };
};
