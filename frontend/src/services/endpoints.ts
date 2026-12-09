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
  content: {
    storeInfo: v1("content", "store_info"),
    faqs: v1("content", "list_faqs"),
    enquiry: v1("content", "submit_enquiry"),
  },
} as const;
