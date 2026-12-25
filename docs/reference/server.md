# Server reference

Layout, deploy steps and GitHub secrets: [`deploy/README.md`](../../deploy/README.md). Tasks:
[Set up a new server](../how-to/set-up-a-server.md), [Read the access log](../how-to/read-the-access-log.md).

## Ports

| Port | Open to | Used by |
|---|---|---|
| 22 | everyone, key login only | SSH, including deploys from GitHub's runners |
| 80, 443 | everyone | Caddy (HTTPS, certificate challenges) |
| 3000 | `127.0.0.1` only | the app, behind Caddy |

## Services

`deploy/docker-compose.yml`: `app`, `worker` and `caddy`. `app` and `worker` run the same image
as `appuser` on the same data volume. Requires Docker Compose 2.24.0 or newer.

## Networks

| Network | Members | Reaches |
|---|---|---|
| `curriculum_default` | `app` (also named `curriculum-app`), `worker`, `caddy` | each other |
| `edge` | `caddy`, plus the web container of each other site | each other, not `app` or `worker` |

The curriculum stack creates `edge`. Other compose projects join it with `external: true`.

## Site files

| Property | Value |
|---|---|
| Directory | `/srv/caddy/sites`, mounted read-only at `/etc/caddy/sites` in the `caddy` container |
| Loaded | every `*.caddy` file, at Caddy start and on `caddy reload` |
| Permissions | readable by everyone (644): the container's root has no permission override |
| Errors | `caddy reload` rejects an invalid file and keeps the running config |

An invalid file left in place stops Caddy from starting, which takes every site down.

## Access log

| Property | Value |
|---|---|
| Covers | the curriculum site; other sites log only if their site file says so |
| File | `/data/access.log` in the `caddy` container (`caddy_data` volume, survives redeploys) |
| Format | one JSON object per request |
| Fields | time, `request.remote_ip`, method, path, status, size, duration |
| Removed | `Cookie`, `Authorization`, `Proxy-Authorization` request headers; `Set-Cookie` response header |
| Rotation | 20 MiB per file, 10 files, 30 days |
| Not included | SSH logins (host journal) and anything that never reached Caddy |

## Container logs

Every service: at most 3 files of 10 MB.

## Volumes

| Volume | Holds | Warning |
|---|---|---|
| `caddy_data` | certificates, ACME account, access log | `docker compose down -v` deletes it; re-issuing certificates hits Let's Encrypt rate limits |
| `data/` bind mount | `curriculum.db`, authoring run records | |
