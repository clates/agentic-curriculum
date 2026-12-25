# Roll back an application release

1. Pause concurrent releases and confirm the target app and worker images support the
   current database schema and installed [application manifest](../reference/server.md#files).
2. From an operator account, supply the full commit SHA of the previous good image.

   ```bash
   sudo -u deploy /usr/local/sbin/curriculum-deploy.sh <previous-sha>
   ```

   Keep the installed command and manifest in place. Restoring files from an older
   checkout could bring back a bundled proxy.
3. Check `/srv/curriculum/current_sha`, the public HTTPS site and worker status before
   resuming releases.

   ```bash
   cd /srv/curriculum
   docker compose --env-file .deploy.env ps
   ```
