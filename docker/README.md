# docker

Two subfolders, split by how many of each the host runs:

| | | |
|---|---|---|
| `app/` | the application stack | **one per environment** — instantiated twice on the VPS, as dev and prod |
| `edge/` | the public reverse proxy | **one per host** — owns `:80`/`:443`, routes to the stacks by hostname |

`app/` is the whole application; `edge/` only exists because both environments
share one machine. Locally you run `app/` alone.

## app/

Two containers:

| Service   | Image base       | Role                                                            |
|-----------|------------------|-----------------------------------------------------------------|
| `web`     | `caddy:2-alpine` | Serves the built Vite app on `:80`, proxies `/api/*` to `backend` |
| `backend` | `python:3.12-slim` | Flask under gunicorn on `:8000`, not published to the host      |

## Run

```bash
cd docker/app
cp .env.example .env             # once: the bucket, the R2 token, the Clerk keys
docker compose up --build        # http://localhost:8080
WEB_PORT=3000 docker compose up  # different host port
```

`.env` is what compose reads the backend's settings out of, and
`.env.example` says what each one is for. It is git-ignored; a shell variable
beats it, so a credential can stay off disk. Without it the stack still comes
up, but `/api/sheets` answers 503.
`npm run stack` from the repo root is the same thing with the file copied for
you and the credentials checked first.

The published port is bound to `127.0.0.1` (see *Deployment* below), so the
stack is reachable from the machine running it and nowhere else.

The frontend is built inside the image (`node:22-alpine` stage runs `npm ci &&
npm run build`), so no local `npm run build` is needed first. The build context
for `web` is the repo root; `backend` builds from `docker/app/backend`.

`web` takes one build arg, the environment's public Clerk key, which Vite
inlines into the bundle. Which bucket saved sheets come from is the `backend` container's runtime setting — `FRETBOOK_NOTES_BUCKET`
and `FRETBOOK_R2_ENDPOINT`, written into each environment's env file by the
deploy — so pointing an environment at another bucket is a restart, not a
rebuild.

## R2 setup

Done once, in the Cloudflare dashboard and GitHub settings:

1. Create two buckets, `fretbook-notes-dev` and `fretbook-notes-prod`. The
   deploy derives the name from the environment. Keep both private: only the
   backend reads them, so they need no public URL and no CORS rule.
2. Create an R2 API token scoped to both, with **Object Read & Write**. It gives
   an access key ID, a secret access key and the endpoint
   `https://<account id>.r2.cloudflarestorage.com`.
3. In the GitHub repository, set the variable `R2_ENDPOINT` and the secrets
   `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY`. A deploy stops early if any is
   missing.
4. Locally, put the same values in `docker/app/.env`.

To copy public sheets in by hand (see the main README), also save the token as
an AWS CLI profile: `aws configure --profile r2`, with region `auto`.

## Layout

```
docker/
  README.md
  app/                    # one stack per environment
    docker-compose.yml    # the template; -p and an env file make it dev or prod
    .env.example          # the shape of the git-ignored .env compose reads
    caddy/
      Dockerfile          # multi-stage: node build -> caddy
      Caddyfile           # static file server + /api reverse proxy
    backend/
      Dockerfile
      requirements.txt
      gunicorn.conf.py    # bind/workers/timeout from env; the log-file tee
      wsgi.py             # gunicorn entrypoint
      app/
        __init__.py       # application factory
        api.py            # /api blueprint
        auth.py           # verifies Clerk session tokens
        sheets.py         # saved and public sheets, read from and written to R2
        purchases.py      # the one-time purchase: Stripe Checkout and its webhook
  edge/                   # one proxy per host
    docker-compose.yml
    Caddyfile             # TLS + hostname routing to each environment
```

`app/caddy/Dockerfile` builds from the **repo root** (`context: ../..`), so the
Vite source is in scope for its node stage; paths inside it are therefore
written from the root, as `docker/app/caddy/...`. `app/backend` builds from its
own directory.

## Backend

The backend serves saved sheets and the one-time purchase, plus
`GET /api/health` (used by the compose healthcheck) and `GET /api/version`.
Register further blueprints in `create_app()`.

Run it outside docker:

```bash
cd docker/app/backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
gunicorn --config gunicorn.conf.py wsgi:app   # http://localhost:8000/api/health
```

Environment knobs (set on the `backend` service in `docker-compose.yml`):
`PORT`, `WEB_CONCURRENCY`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`, `LOG_LEVEL`,
`LOG_FILE`.

### Logs

Everything the backend writes — gunicorn's access and error logs, and any
`print()` in the app — goes to **both** the container's streams and
`/var/log/output.log` inside the container:

```bash
docker compose logs -f backend                        # as before
docker compose exec backend cat /var/log/output.log   # the same lines, kept
docker compose exec backend tail -f /var/log/output.log
```

`gunicorn.conf.py` does it by wrapping `sys.stdout`/`sys.stderr` in a tee
before the arbiter builds its handlers and forks, so the workers and gunicorn
itself are covered without anything opting in. The streams are kept because
`docker compose logs` is what `npm run stack:logs` and `deploy-local.sh` read;
the file is there because they are a tail, and a debug print scrolls out of
them. It is a plain file in the image's writable layer, created in the
Dockerfile and owned by `appuser` — it goes when the container does, and
nothing rotates it. `LOG_FILE` moves it, and `LOG_FILE=` turns it off.

## Deployment

Both environments run on a **single VPS**, deployed by
`.github/workflows/on_merge_dev.yml` (branch `dev`) and `on_merge_main.yml`
(branch `main`). Everything that could collide between them is namespaced by
environment, and neither app stack holds a public port:

```
VPS
└─ edge caddy :80/:443              docker/edge/, run from /opt/fretbook-edge
   ├─ PROD_DOMAIN → 127.0.0.1:8081     project fretbook-prod, /opt/fretbook-prod
   └─ DEV_DOMAIN  → 127.0.0.1:8082     project fretbook-dev,  /opt/fretbook-dev
```

| Namespaced by environment | dev | prod |
|---------------------------|-----|------|
| Checkout                  | `/opt/fretbook-dev` | `/opt/fretbook-prod` |
| Sheets bucket             | `fretbook-notes-dev` | `fretbook-notes-prod` |
| Compose project           | `fretbook-dev` | `fretbook-prod` |
| Image tags                | `fretbook-*:dev` | `fretbook-*:prod` |
| Loopback port             | `8082` | `8081` |
| Deploy env file           | `/opt/fretbook-dev-deploy.env` | `/opt/fretbook-prod-deploy.env` |

Deploying one environment rebuilds only its own project, so the other keeps
serving throughout. Both workflows share a single concurrency group, because
each run also re-applies the shared edge proxy.

## Hourly user count

Each deploy also installs `/etc/cron.d/fretbook-user-count`, which runs
`edge/count-unique-ips.sh` at five past every hour. It reads the edge's JSON
access log and appends the previous UTC hour's distinct production client IPs,
loopback excluded, to `/var/log/fretbook/user-count.log`:

```
2026-12-01T13:00Z 42
```

A row reading `error` means `docker logs` failed for that hour. Unique IPs
overcount bots and undercount shared networks; Umami's dashboard is the
browser-only view of the same traffic.

## TLS

The edge proxy terminates TLS for the whole box and issues certificates over
HTTP-01 — no DNS provider credentials, just port 80 open and an A record for
each hostname pointing at the VPS. Certificates live in the `caddy_data` named
volume, so redeploys do not re-issue them.

`caddy/Caddyfile` (the inner, per-environment proxy) therefore stays on plain
`:80` with `auto_https off`: it only ever sees traffic forwarded from the edge
over loopback. Locally there is no edge at all, which is why
`docker compose up` still serves plain HTTP on `localhost:8080`.

Adding a third environment means a loopback port and a site block in
`edge/Caddyfile`, a caller workflow, and a `case` arm in `deploy.yml`.
