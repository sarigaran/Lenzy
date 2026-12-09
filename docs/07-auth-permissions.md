# 7. Authentication & Permissions

## 7.1 Identities

| Actor | Frappe user type | Access surface |
|---|---|---|
| Customer | Website User, role `Customer` | Next.js storefront only (via BFF proxy → whitelisted API) |
| Staff | System User, functional roles | Desk at `admin.` subdomain, 2FA enforced |
| Supplier | System User, role `Supplier User`, User Permission → Supplier | Desk, restricted workspace (or portal later) |
| Integrations | API key/secret user with minimal role | server-to-server only |

## 7.2 Customer authentication flow

```
1. Browser POST /api/auth/login {email|mobile, password}     (Next route handler)
2. Next checks Origin header, rate limits by IP
3. Next → Frappe POST /api/method/lens_commerce.api.v1.auth.login
      Frappe LoginManager authenticates (bcrypt/pbkdf2 via frappe.utils.password)
      returns sid (Set-Cookie) + csrf_token (frappe.sessions.get_csrf_token())
4. Next sets cookies on storefront domain:
      lc_sid   httpOnly; Secure; SameSite=Lax; Path=/; Max-Age = session expiry
      lc_csrf  httpOnly; Secure; SameSite=Lax
      lc_auth  (non-httpOnly flag "1" so UI knows logged-in state; no secret)
5. Subsequent calls: browser → /api/frappe/... ; proxy attaches
      Cookie: sid=<lc_sid>, X-Frappe-CSRF-Token: <lc_csrf>, X-Forwarded-For
6. Logout: proxy → auth.logout; cookies cleared.
7. 401 from Frappe → proxy clears cookies → client redirects to /login?next=...
```

- Session expiry: Frappe `session_expiry` 7 days for Website Users (sliding), staff 12h.
- Password policy: Frappe `minimum_password_score` = 3; lockout via `allow_consecutive_login_attempts` = 5, `allow_login_after_fail` = 300s.
- Email verification required before checkout. Optional mobile OTP login (Phase 3b; SMS via DLT-registered templates).
- CSRF: (a) browser→Next protected by SameSite=Lax + Origin/Referer check on all non-GET route handlers; (b) Next→Frappe carries Frappe CSRF token.
- Staff: Frappe 2FA (TOTP) mandatory for all System Users; Desk optionally IP-allowlisted in Nginx.

## 7.3 Roles

| Role | Scope |
|---|---|
| Customer | own profile, addresses, Rx, cart, orders, returns, reviews, wishlist — through API only |
| Lens Admin | everything in lens_commerce; settings; force transitions |
| Catalog Manager | Brand, Category, Product, Spec, Variant, Lens Power, Review moderation, Coupon, FAQ |
| Order Manager | Sales Order (no price edit), Fulfilment, Shipment, Return Request, Purchase Order create |
| Purchase Manager | Supplier, Supplier Product, Purchase Order |
| Inventory Manager | Warehouse, Inventory (read), Stock Batch, receive POs, adjustments |
| Optometrist | Prescription, Prescription Verification (only role with clinical fields besides owner) |
| Support Agent | read Customer Profile (masked DOB), Sales Order, Shipment, Return Request; create Return Request; **no** Prescription access |
| Finance | Payment Record, Refund Record, financial reports |
| Supplier User | own POs (read + allow-on-submit supplier fields), own Shipments create, own Supplier Product availability |
| Auditor | read-only Audit Log, reports |

## 7.4 Permission matrix (DocType level; R read, W write, C create, S submit, X cancel, D delete)

| DocType | Customer* | Admin | Catalog | Order | Purchase | Inventory | Optom. | Support | Finance | Supplier |
|---|---|---|---|---|---|---|---|---|---|---|
| Customer Profile / Address | R W C (own) | all | – | R | – | – | R (name only) | R | R | – |
| Product, Brand, Category, Variant, Spec | – (API) | all | R W C D | R | R | R | R | R | R | – |
| Supplier / Supplier Product | – | all | R | R | R W C | R | – | – | R | R W (own, availability) |
| Stock Batch / Inventory | – | all | – | R | R | R W C | – | – | R | – |
| Stock Movement | – | R | – | R | – | R (C via service) | – | – | R | – |
| Prescription | R W C (own, Draft) | all | – | – | – | – | R W | – | – | – |
| Prescription Verification | – | all | – | R (status) | – | – | R W C | – | – | – |
| Shopping Cart | own via API | R | – | R | – | – | – | R | – | – |
| Sales Order | R (own) | all | – | R W S X | R | R | R (Rx-linked) | R | R | – |
| Purchase Order | – | all | – | R C S | R W C S X | R | – | – | R | R W (own, allow_on_submit fields) |
| Fulfilment / Shipment | R (own, via API) | all | – | R W C | R | R W | – | R | – | R C (own) |
| Payment / Refund Record | R (own) | all | – | R | – | – | – | R | R W C S X | – |
| Return Request | R C (own) | all | – | R W | – | R W | – | R C | R | – |
| Review | R C (own) | all | R W | – | – | – | – | R | – | – |
| Coupon | – | all | R W C D | R | – | – | – | R | R | – |
| Audit Log | – | R | – | – | – | – | – | – | – | – |

\* **As built (Phase 3):** the Customer role has **no** DocType permissions at all (deny by default). Every customer read/write goes through `lens_commerce.api.v1`, which resolves the customer from the session (`require_customer`) and filters by it. The request guard additionally blocks Website Users from `/api/resource`, `/api/v2/document`, `frappe.client.*` and `upload_file`.

**Implementation notes**
- Supplier scoping: a user listed in a Supplier's `portal_users` automatically gets the Supplier User role; `permissions.py` restricts Supplier, Supplier Product, Purchase Order, Fulfilment and Shipment to that supplier for users without a staff role. `has_permission` hooks must return `True` to defer (Frappe treats `None` as deny).
- Field-level (permlevel 1) rows: Prescription clinical fields → Optometrist, Lens Admin; Sales Order internal notes → Order Manager (rw), Finance (r); Purchase Order drop-ship address → Purchase/Order Manager, Supplier User (r); Payment gateway payload → Finance (r); Customer Profile block flag → Lens Admin, Support (r).
- Staff 2FA: off by default for local dev; set site config `lens_enforce_staff_2fa: 1` and run `bench migrate` in production to enable it for all desk roles.
- Password policy (score ≥ 3), lockout after 5 failures for 300 s, and logout on password reset are applied on install/migrate.
- Emails that fail to send (no outgoing account) are logged to Error Log and never block registration or reset.

## 7.5 Record-level enforcement

```python
# hooks.py
permission_query_conditions = {
    "Customer Profile": "lens_commerce.permissions.customer_profile_query",
    "Customer Address": "lens_commerce.permissions.customer_owned_query",
    "Prescription": "lens_commerce.permissions.prescription_query",
    "Sales Order": "lens_commerce.permissions.customer_owned_query",
    "Shopping Cart": "lens_commerce.permissions.customer_owned_query",
    "Return Request": "lens_commerce.permissions.customer_owned_query",
    "Payment Record": "lens_commerce.permissions.customer_owned_query",
    "Purchase Order": "lens_commerce.permissions.supplier_owned_query",
    "Shipment": "lens_commerce.permissions.shipment_query",
}
has_permission = { ... same doctypes → lens_commerce.permissions.has_*_permission }
before_request = ["lens_commerce.security.guard.block_resource_api_for_customers"]
```

- Supplier scoping: User Permission (`Supplier` = theirs, apply to all doctypes) + `supplier_owned_query`.
- Field-level: permlevel 1 on clinical Rx fields, internal notes, gateway responses, drop-ship address; only roles granted level 1 can read.
- API services always resolve `customer = Customer Profile for frappe.session.user` and filter by it — never accept `customer` from the client.

## 7.6 Other security controls

| Control | Implementation |
|---|---|
| Rate limiting | Nginx `limit_req` (global/IP), Next proxy per-IP limiter (auth, checkout), Frappe `@rate_limit` per endpoint |
| Input validation | zod on client; Frappe type annotations + service validation server-side; server re-prices everything |
| File uploads | private files only for Rx/returns/POD; whitelist extensions + MIME sniff + size limit; random file names; no public URL |
| Secure file access | download via permission-checked endpoint; Audit Log `Download File` |
| Audit logging | `doc_events["*"]` for tracked DocTypes → Audit Log (diff with masking); explicit log for Rx views, logins, exports, permission denials |
| Secrets | `site_config.json` / env (`.env` never committed), Frappe `Password` fields encrypted with site `encryption_key`; separate keys per env |
| Transport | TLS 1.2+, HSTS, secure cookies; Frappe bound to 127.0.0.1 |
| Headers | CSP, X-Frame-Options DENY (storefront), Referrer-Policy, Permissions-Policy (Next middleware + Nginx) |
| Dependency hygiene | `pip-audit`, `npm audit` in CI; pinned versions |
| Backups | encrypted daily DB + private files to S3 (ap-south-1), restore drill quarterly |
| Monitoring | Frappe Error Log, Sentry (optional), uptime check, CERT-In compliant log retention |
