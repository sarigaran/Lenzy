import type { LensParams } from "@/types/catalog";

export type CartEye = "Right" | "Left" | "Both" | "N/A";

export type GstSplit = {
  place_of_supply_state: string | null;
  type: "CGST+SGST" | "IGST" | null;
  cgst: number;
  sgst: number;
  igst: number;
};

export type CartTotals = {
  coupon: string | null;
  coupon_error: string | null;
  mrp_total: number;
  savings_on_mrp: number;
  subtotal: number;
  discount_amount: number;
  shipping_charge: number;
  free_shipping: boolean;
  free_shipping_threshold: number;
  cod_charge: number;
  cod_available: boolean;
  cod_unavailable_reason: string | null;
  taxable_amount: number;
  tax_amount: number;
  gst: GstSplit;
  grand_total: number;
};

export type ServerCartLine = {
  id: string;
  line_group: string | null;
  eye: CartEye;
  product: { slug: string; name: string; image: string | null; requires_prescription: boolean };
  variant: string;
  sku: string;
  params: LensParams;
  qty: number;
  mrp: number;
  unit_price: number;
  amount: number;
  prescription: string | null;
};

export type ServerCart = {
  id: string | null;
  lines: ServerCartLine[];
  count: number;
  requires_prescription: boolean;
  totals: CartTotals;
};

/** Shape shared by guest (local) and server cart lines in the UI. */
export type CartLineView = {
  id: string;
  lineGroup: string | null;
  eye: CartEye;
  productSlug: string;
  productName: string;
  image: string | null;
  sku: string;
  params: LensParams;
  qty: number;
  unitPrice: number;
  mrp: number;
  requiresPrescription: boolean;
};

export type Address = {
  id: string;
  label: "Home" | "Work" | "Other";
  address_type: "Shipping" | "Billing" | "Both";
  full_name: string;
  phone: string;
  address_line1: string;
  address_line2: string | null;
  landmark: string | null;
  city: string;
  state: string;
  pincode: string;
  gstin: string | null;
  is_default: boolean;
};

export type AddressInput = Omit<Address, "id" | "is_default"> & { is_default?: boolean };

export type RxOption = {
  name: string;
  patient_name: string;
  prescription_date: string;
  expiry_date: string | null;
  status: "Approved" | "Submitted" | "Under Review";
};

export type CheckoutSummary = ServerCart & {
  prescription: { required: boolean; satisfied: boolean; mode: string; options: RxOption[] };
  payment_methods: { id: "COD"; label: string; available: boolean; reason: string | null; charge: number }[];
  eta_days: number | null;
};

export type OrderStatus =
  | "Pending"
  | "Prescription Pending"
  | "Prescription Under Review"
  | "Prescription Approved"
  | "Processing"
  | "Supplier Assigned"
  | "Purchase Order Created"
  | "Confirmed"
  | "Dispatched"
  | "Shipped"
  | "Delivered"
  | "Cancelled"
  | "Return Requested"
  | "Returned"
  | "Refunded";

export type OrderSummaryRow = {
  id: string;
  order_date: string;
  status: OrderStatus;
  payment_status: string;
  grand_total: number;
  item_count: number;
};

export type OrderItem = {
  id: string;
  line_group: string | null;
  eye: CartEye;
  product: { slug: string; name: string; image: string | null };
  sku: string;
  params: LensParams;
  qty: number;
  mrp: number;
  unit_price: number;
  discount_amount: number;
  gst_rate: number;
  taxable_value: number;
  tax_amount: number;
  amount: number;
  status: string;
  returned_qty: number;
};

export type OrderRx = {
  id: string;
  patient_name: string;
  status: RxStatus;
  review_status: "Pending" | "Under Review" | "Needs Info" | "Approved" | "Rejected" | null;
  review_note: string | null;
};

export type RxStatus = "Draft" | "Submitted" | "Under Review" | "Approved" | "Rejected" | "Expired";

export type RxEye = {
  sph: number | null;
  cyl: number | null;
  axis: number | null;
  add: number | null;
  bc: number | null;
  dia: number | null;
  brand: string | null;
};

export type Prescription = {
  id: string;
  patient_name: string;
  relation: "Self" | "Spouse" | "Child" | "Parent" | "Other";
  prescription_type: "Contact Lens" | "Spectacle";
  prescription_date: string;
  expiry_date: string | null;
  prescriber_name: string | null;
  prescriber_registration_no: string | null;
  clinic_name: string | null;
  od: RxEye;
  os: RxEye;
  status: RxStatus;
  needs_info: boolean;
  review_note: string | null;
  has_file: boolean;
  file_type: "pdf" | "jpg" | "png" | null;
  verified_on: string | null;
  created: string;
  can_edit: boolean;
  can_submit: boolean;
  can_delete: boolean;
  usable: boolean;
};

export type OrderDetail = {
  id: string;
  order_date: string;
  status: OrderStatus;
  payment_status: string;
  payment_method: string;
  prescription_required: boolean;
  prescription: OrderRx | null;
  shipping_address: string | null;
  billing_address: string | null;
  place_of_supply_state: string | null;
  coupon: string | null;
  customer_notes: string | null;
  can_cancel: boolean;
  items: OrderItem[];
  totals: {
    subtotal: number;
    discount_amount: number;
    shipping_charge: number;
    cod_charge: number;
    taxable_amount: number;
    cgst: number;
    sgst: number;
    igst: number;
    grand_total: number;
  };
  history: { status: OrderStatus; at: string }[];
  shipments: OrderShipment[];
  can_return: boolean;
  return_window_until: string | null;
  returnable: Record<string, number>;
  returns: OrderReturn[];
};

export type ReturnStatus = "Requested" | "Approved" | "Rejected" | "Pickup Scheduled" | "Received" | "Inspected" | "Refund Initiated" | "Closed";

export type OrderReturn = {
  id: string;
  status: ReturnStatus;
  requested_on: string;
  reason: string;
  resolution: "Refund" | "Replacement";
  rejection_reason: string | null;
  refund_amount: number | null;
  refunds: { amount: number; status: "Pending" | "Processed" | "Failed"; processed_on: string | null; method: string }[];
  pickup: { carrier: string; tracking_number: string; tracking_url: string | null; status: string } | null;
  items: { id: string; qty: number; received_qty: number; accepted_qty: number }[];
};

export type ShipmentStatus = "Dispatched" | "In Transit" | "Out for Delivery" | "Delivered" | "Delivery Failed" | "RTO" | "Lost";

export type OrderShipment = {
  id: string;
  status: ShipmentStatus;
  carrier: string;
  tracking_number: string;
  tracking_url: string | null;
  dispatched_on: string | null;
  expected_delivery: string | null;
  delivered_on: string | null;
  items: { id: string; qty: number }[];
  events: { at: string; status: string; location: string | null }[];
};
