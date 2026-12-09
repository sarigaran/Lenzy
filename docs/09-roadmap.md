# 9. Implementation Roadmap

Each phase ends with: tests passing (`bench --site lens.localhost run-tests --app lens_commerce`, `npm run lint && npm run typecheck && npm test`), `graphify update .`, docs updated.

| Phase | Deliverables | Exit criteria |
|---|---|---|
| **1. Frappe setup** | bench init (pinned Frappe version), site `lens.localhost`, `lens_commerce` app via `bench new-app`, modules.txt, hooks skeleton, Settings Single, install.py, repo layout, .gitignore, env examples | app installs cleanly on fresh site; `bench migrate` idempotent |
| **2. DocTypes** | all DocTypes in 03 with JSON, controllers (validation), child tables, naming series, composite uniques, fixtures (roles, Lens Power seed, warehouses) | each DocType creatable in Desk; controller unit tests for validation rules |
| **3. Auth & permissions** | roles, DocPerms, permission hooks, before_request guard, `auth.*` APIs, register/login/logout, password policy, 2FA for staff, Audit Log hooks | permission tests: customer A cannot read customer B data via resource or method APIs |
| **4. Catalogue** | Brand/Category/Product admin UX, spec + variant generator, `catalog.*` APIs with filters/facets, reviews, revalidation hook | list/filter/facet API tests; variant resolve correct for spherical/toric/multifocal |
| **5. Next.js site** | Next scaffold, Tailwind + shadcn, layout, Home/Products/Categories/Brands/Product detail/About/Contact/FAQ, BFF proxy, auth pages, account shell, configurator | Lighthouse ≥ 90 perf/a11y on catalogue; proxy allowlist tests |
| **6. Cart & checkout** | guest store + server cart + merge, pricing/tax/coupon/shipping services, checkout pages, `place_order` with idempotency, COD Payment Record | concurrent place_order test (no oversell, no duplicates); GST split tests |
| **7. Prescriptions** | Rx upload/manage pages, private files, verification workflow, Rx↔order matching, optometrist Desk queue | Rx privacy tests (support agent denied); state transitions tested |
| **8. Suppliers & purchasing** | Supplier, Supplier Product, PO lifecycle, supplier role + Desk workspace, confirm/reject/dispatch APIs, PO email | supplier A cannot see supplier B POs; reject → re-route works |
| **9. Inventory** | Warehouse, batches, FEFO allocation, movements ledger, receiving, adjustments, expiry jobs, rebuild_inventory | expired / short-dated batches never allocated; ledger invariant holds after random op sequences |
| **10. Orders & fulfilment** | state machine, router (split by source/method), fulfilment lifecycle, Desk buttons, order pages (history, details), notifications | every allowed/denied transition tested; split order with 2 suppliers + own stock end-to-end |
| **11. Shipments & returns** | shipments (both methods, both legs), tracking page, returns workflow, refund records, quarantine stock | return outside window rejected; refunds ≤ paid; tracking timeline correct |
| **12. Reports** | Sales Register (GST), Order status, Supplier performance, Near-expiry, Stock ledger, Rx TAT, Returns, Coupon usage, Abandoned carts | reports match test fixtures |
| **13. Testing & deployment** | E2E (Playwright) for core journeys, load test checkout, Nginx/supervisor/systemd configs, backups to S3, monitoring, security review, compliance gate (08 §8.11) | staging sign-off; restore drill passes |

## Local dev prerequisites

- MariaDB 10.6+/11.x with `character-set-server=utf8mb4`, `collation-server=utf8mb4_unicode_ci`
- Redis 6+
- Python per Frappe version (v15 → 3.11/3.12 via `uv`/pyenv; local default is 3.14)
- Node 18+/20+ (local 22 OK), yarn (for Frappe asset build)
- wkhtmltopdf (invoice PDFs)
