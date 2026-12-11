/** Typed Frappe method names (the BFF only forwards lens_commerce.api.v1.*). */
const v1 = (module: string, fn: string) => `lens_commerce.api.v1.${module}.${fn}` as const;

export const endpoints = {
  auth: {
    me: v1("auth", "me"),
    login: v1("auth", "login"),
    logout: v1("auth", "logout"),
    register: v1("auth", "register"),
    forgotPassword: v1("auth", "forgot_password"),
    resetPassword: v1("auth", "reset_password"),
    changePassword: v1("auth", "change_password"),
    verifyEmail: v1("auth", "verify_email"),
    resendVerification: v1("auth", "resend_verification"),
  },
  catalog: {
    home: v1("catalog", "home"),
    listProducts: v1("catalog", "list_products"),
    facets: v1("catalog", "get_facets"),
    product: v1("catalog", "get_product"),
    resolveVariant: v1("catalog", "resolve_variant"),
    brands: v1("catalog", "list_brands"),
    brand: v1("catalog", "get_brand"),
    categories: v1("catalog", "list_categories"),
    suggest: v1("catalog", "search_suggest"),
  },
  reviews: {
    list: v1("reviews", "list_reviews"),
    create: v1("reviews", "create_review"),
    mine: v1("reviews", "my_reviews"),
  },
  wishlist: {
    get: v1("wishlist", "get"),
    add: v1("wishlist", "add"),
    remove: v1("wishlist", "remove"),
  },
  cart: {
    get: v1("cart", "get"),
    addItem: v1("cart", "add_item"),
    updateItem: v1("cart", "update_item"),
    removeItem: v1("cart", "remove_item"),
    applyCoupon: v1("cart", "apply_coupon"),
    removeCoupon: v1("cart", "remove_coupon"),
    mergeGuestCart: v1("cart", "merge_guest_cart"),
    attachPrescription: v1("cart", "attach_prescription"),
  },
  checkout: {
    checkPincode: v1("checkout", "check_pincode"),
    summary: v1("checkout", "get_summary"),
    placeOrder: v1("checkout", "place_order"),
  },
  account: {
    listAddresses: v1("account", "list_addresses"),
    addAddress: v1("account", "add_address"),
    updateAddress: v1("account", "update_address"),
    deleteAddress: v1("account", "delete_address"),
    setDefaultAddress: v1("account", "set_default_address"),
  },
  orders: {
    list: v1("orders", "list"),
    get: v1("orders", "get"),
    attachPrescription: v1("orders", "attach_prescription"),
    cancel: v1("orders", "cancel"),
  },
  returns: {
    create: v1("returns", "create"),
  },
  prescriptions: {
    list: v1("prescriptions", "list"),
    get: v1("prescriptions", "get"),
    create: v1("prescriptions", "create"),
    update: v1("prescriptions", "update"),
    submit: v1("prescriptions", "submit"),
    delete: v1("prescriptions", "delete"),
    download: v1("prescriptions", "download"),
  },
  content: {
    storeInfo: v1("content", "store_info"),
    faqs: v1("content", "list_faqs"),
    enquiry: v1("content", "submit_enquiry"),
  },
} as const;
