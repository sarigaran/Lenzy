# Lens Commerce

Contact lens e-commerce platform for India.
Next.js storefront + Frappe v16 custom app `lens_commerce` + MariaDB.

Architecture and plans: see [docs/](docs/README.md).

## Layout

```
backend/lens_commerce   Frappe app (symlinked into frappe-bench/apps)
frontend/               Next.js storefront
deploy/                 nginx, systemd, scripts, env examples
docs/                   architecture, DocTypes, API, workflows, compliance, roadmap
frappe-bench/           local dev bench (gitignored)
```

## Local development

Setting up a new machine? See [docs/setup.md](docs/setup.md) first.

Prerequisites: Python 3.14, Node 24 (`nvm use 24`), yarn, MariaDB 11.x (utf8mb4), Redis, wkhtmltopdf (invoices).

```bash
# 1. one-time: MariaDB admin user for bench (TCP + password)
#    store credentials in .secrets/dev-db.env (see deploy/env/dev-db.env.example)

# 2. bench + site
nvm use 24
bench init --frappe-branch version-16 --python python3.14 --skip-redis-config-generation frappe-bench
ln -s ../../backend/lens_commerce frappe-bench/apps/lens_commerce
cd frappe-bench
./env/bin/pip install -e apps/lens_commerce
echo lens_commerce >> sites/apps.txt
source ../.secrets/dev-db.env
bench new-site lens.localhost --db-root-username "$DB_ROOT_USER" --db-root-password "$DB_ROOT_PASSWORD" --admin-password admin
bench --site lens.localhost install-app lens_commerce
bench --site lens.localhost set-config developer_mode 1
bench use lens.localhost
bench start
```

Desk: http://lens.localhost:8000/app

```bash
# 3. demo data (dev only): fictional brands, 532 SKUs, seller info, FAQs
bench --site lens.localhost execute lens_commerce.demo.seed_demo_catalog

# 4. storefront
cd ../frontend
cp .env.example .env.local      # FRAPPE_INTERNAL_URL, FRAPPE_SITE_NAME, REVALIDATE_SECRET
npm install
npm run dev                      # http://localhost:3000  (or: npm run build && npm start)
npm run lint && npm run typecheck
```

For cache refresh, set Lens Commerce Settings > Storefront Revalidate URL to
`http://localhost:3000/api/revalidate` and the secret to the same `REVALIDATE_SECRET`.
