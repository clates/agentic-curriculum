# Curriculum application server

## Services and networks

| Component | Configuration |
|---|---|
| `app` | Next.js and API. Host binding `127.0.0.1:3000`. Health check at `/api/health` |
| `worker` | Same image, scheduler and queue, user 1000, no published ports |
| `curriculum_default` | Compose network for the app and worker. The app retains the `curriculum-app` alias for proxy rollback |
| `curriculum-edge` | External Docker network dedicated to the reverse proxy and app. App alias `curriculum-app:3000` |
| HTTPS | Managed separately, including certificates, access logs and redirects. The proxy preserves Host and sets X-Forwarded-For and X-Forwarded-Proto |
| Container logs | Docker json-file, three files of 10 MB each per service |

## Files

| Path | Contents |
|---|---|
| `/usr/local/sbin/curriculum-deploy.sh` | Root-installed copy of `deploy/deploy.sh`, invoked by the restricted CI key |
| `/etc/curriculum/docker-compose.yml` | Root-installed copy of `deploy/docker-compose.yml`. Application releases use this manifest for every image revision |
| `/srv/curriculum/docker-compose.yml` | Symlink to the installed manifest for operator commands |
| `/srv/curriculum/.env` | App settings and secrets, mode 600 |
| `/srv/curriculum/.deploy.env` | Selected application image |
| `/srv/curriculum/current_sha` | Last successful application release |
| `/srv/curriculum/data/` | SQLite database and authoring records |
| `/srv/curriculum/artifacts/`, `logs/` | Generated work and application logs |

## Release controls

A merge to main or manual main release runs CI and publishes an image to Docker Hub.
The deploy job fails before SSH unless the GitHub repository variable
`CURRICULUM_APP_ONLY_READY` is exactly `true`. Earlier workflow versions lack this check.

The forced command accepts a 40-character commit SHA, one space and a 64-character SHA-256
digest of `deploy/docker-compose.yml` from the release checkout, both in lowercase hex.
The command rejects a mismatched installed manifest before changing image selection or
calling Docker. After a match, it pulls the image, starts the two
services and checks local application health. A startup or health failure triggers a rollback
attempt to the last successful image. The job reports failure even when rollback succeeds.
Image rollback leaves database changes in place.

The CI key is restricted to the release command. The deploy account belongs to the Docker
group and retains host-wide daemon privileges. The command's scope does not isolate that
account from other services on the host.

| GitHub secret | Purpose |
|---|---|
| `DEPLOY_HOST` | SSH destination |
| `DEPLOY_SSH_KEY` | CI private key |
| `DEPLOY_KNOWN_HOSTS` | Independently verified SSH host key record |
| `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | Registry publishing credentials |
