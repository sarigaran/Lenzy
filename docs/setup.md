# New Machine Setup

Checklist for running Lens Commerce on a fresh development machine.
The quick-start commands live in the root [README](../README.md); this page covers
prerequisites, files that are not in git, and the gotchas the quick start skips.

## 1. Prerequisites

| Tool | Version | Check |
|------|---------|-------|
| Python | **3.14** (required by Frappe v16) | `python3.14 --version` |
| Node | **>= 24** (v22 fails the asset build) | `node -v` — `nvm install 24 && nvm use 24` |
| yarn + npm | latest | `yarn -v` |
| MariaDB | **11.x**, utf8mb4 | `mariadb --version` |
| Redis | any recent | `redis-cli ping` → `PONG` |
| wkhtmltopdf | for invoice PDFs | `wkhtmltopdf -V` |
| frappe-bench CLI | latest | `pip install frappe-bench` or `uv tool install frappe-bench` |
| git | any | |

macOS:

```bash
brew install mariadb redis wkhtmltopdf
brew services start mariadb
brew services start redis
```

If bench build/start commands pick up an older system Node, prefix them with the
Node 24 path, e.g. `export PATH="$HOME/.nvm/versions/node/v24.x.x/bin:$PATH"`.

## 2. MariaDB

1. Set utf8mb4 as the server default in `my.cnf`:

   ```ini
   [mysqld]
   character-set-server = utf8mb4
   collation-server = utf8mb4_unicode_ci

   [mysql]
   default-character-set = utf8mb4
   ```

2. Create an admin user bench can use over TCP with a password (bench needs it to create the site database).
3. Copy `deploy/env/dev-db.env.example` to `.secrets/dev-db.env` and fill in `DB_ROOT_USER` / `DB_ROOT_PASSWORD`.

## 3. Things not in git

A fresh clone does **not** contain these. Recreate them:

| Item | How |
|------|-----|
| `frappe-bench/` | `bench init` (see README step 2) |
| `.secrets/dev-db.env` | from `deploy/env/dev-db.env.example` |
| `frontend/.env.local` | from `frontend/.env.example` |
| Site database + uploaded files | new empty site, or restore a backup (below) |

To carry existing data over instead of starting from the demo seed:

```bash
# old machine
cd frappe-bench
bench --site lens.localhost backup --with-files
# files land in sites/lens.localhost/private/backups/

# new machine, after `bench new-site` + `install-app`
bench --site lens.localhost restore <database.sql.gz> \
  --with-public-files <files.tar> \
  --with-private-files <private-files.tar>
bench --site lens.localhost migrate
```

## 4. Bench gotchas

- **Redis config.** `bench init` runs with `--skip-redis-config-generation`, so add the
  Redis URLs to `frappe-bench/sites/common_site_config.json` yourself:

  ```json
  "redis_cache": "redis://127.0.0.1:6379/10",
  "redis_queue": "redis://127.0.0.1:6379/11",
  "redis_socketio": "redis://127.0.0.1:6379/10"
  ```

  If other projects share this Redis, pick DB numbers they don't use.
- **`frappe_user`** in `common_site_config.json` must match the new machine's OS username.
- **App symlink** is relative. Run it from the repo root:
  `ln -s ../../backend/lens_commerce frappe-bench/apps/lens_commerce`
- **Crontab step** in `bench init` may fail in sandboxed shells. That's harmless for dev.
- **Hostname.** If `lens.localhost` does not resolve, add `127.0.0.1 lens.localhost` to `/etc/hosts`.
- **Hand-edited DocType JSON** must bump `modified`, or `bench migrate` skips it.

Then continue with the README: `new-site` → `install-app` → `developer_mode 1` →
`bench start` → optional demo seed.

## 5. Frontend

```bash
cd frontend
cp .env.example .env.local   # set REVALIDATE_SECRET
npm install
npm run dev                  # http://localhost:3000
```

In Desk → **Lens Commerce Settings**, set Storefront Revalidate URL to
`http://localhost:3000/api/revalidate` and the secret to the same `REVALIDATE_SECRET`.

## 6. Ports

| Port | Service |
|------|---------|
| 8000 | Frappe web |
| 9000 | socketio |
| 6787 | file watcher |
| 3000 | Next.js |
| 6379 | Redis |
| 3306 | MariaDB |

## 7. Verify

- http://lens.localhost:8000/app — log in as Administrator
- http://localhost:3000 — storefront lists products
- Checks pass:

  ```bash
  cd frappe-bench
  bench --site lens.localhost run-tests --app lens_commerce
  cd ../frontend
  npm run lint && npm run typecheck
  cd ..
  uvx ruff@0.13.0 check backend   # ruff >= 0.13; older versions reject py314
  ```

## Security

`admin` / `admin` and `REVALIDATE_SECRET=change-me` are dev-only values. On any machine
reachable from a network, change them, keep `developer_mode` off, and deploy with the
configs in `deploy/` (nginx, systemd) rather than `bench start`.
