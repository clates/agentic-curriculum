# Roll back an application release

1. Pause concurrent releases and confirm the target app and worker images support the
   current database schema and installed [application manifest](../reference/server.md#files).
2. Obtain operator sign-off on the image and manifest pairing. Use the full previous
   image SHA and the approved SHA-256 digest of the installed **application-only** manifest
   from the release record. This also applies when the older image predates the proxy handoff.
   Never use the older bundled proxy manifest or rerun its release workflow.

   ```bash
   sudo -u deploy /usr/local/sbin/curriculum-deploy.sh "$PREVIOUS_SHA" "$APPROVED_MANIFEST_SHA256"
   ```

   Keep the installed command and manifest in place. Restoring files from an older
   checkout could bring back a bundled proxy.
3. Check `/srv/curriculum/current_sha`, the public HTTPS site and worker status before
   resuming releases.

   ```bash
   cd /srv/curriculum
   docker compose --env-file .deploy.env ps
   ```
