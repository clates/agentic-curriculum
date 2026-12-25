# Install an updated application deployment command and manifest

Use this procedure for a server already running the application behind a separately managed
HTTPS proxy. For a fresh host, [set up a new server](set-up-a-server.md).

1. Set the GitHub Actions repository variable `CURRICULUM_APP_ONLY_READY` to `false`.
   Pause releases, including old workflow runs, and wait for in-flight deploys to stop.
   Keep shell access through an operator account. If the current Compose stack still owns
   HTTPS, complete the separate proxy handoff before replacing its project file.
2. Record the running image SHA and save the installed command, manifest and operator
   symlink target in protected rollback storage. Confirm that the previous application image
   can run against the proposed manifest. Verify the external `curriculum-edge` network
   exists and the proxy uses `curriculum-app:3000`.
3. From a clean, reviewed checkout of the target revision, check that Compose lists only
   `app` and `worker`. Record the manifest digest with the revision.

   ```bash
   bash -n deploy/deploy.sh
   docker compose --project-directory /srv/curriculum -p curriculum \
     --env-file /srv/curriculum/.deploy.env -f deploy/docker-compose.yml config --services
   sha256sum deploy/docker-compose.yml
   ```

4. As root, install the reviewed files while deployment is paused. If the operator link is
   absent, first confirm the old project file has been archived and removed from that path.

   ```bash
   install -d -o root -g root -m 755 /etc/curriculum
   install -o root -g root -m 644 deploy/docker-compose.yml /etc/curriculum/docker-compose.yml
   install -o root -g root -m 755 deploy/deploy.sh /usr/local/sbin/curriculum-deploy.sh
   ln -sfn /etc/curriculum/docker-compose.yml /srv/curriculum/docker-compose.yml
   cmp deploy/docker-compose.yml /etc/curriculum/docker-compose.yml
   cmp deploy/deploy.sh /usr/local/sbin/curriculum-deploy.sh
   ```

5. Verify the restricted CI key uses the installed command. After operator approval,
   set `CURRICULUM_APP_ONLY_READY` to exactly `true` and start a fresh main release.
   Check the running image, public HTTPS site and worker before resuming normal releases.
   If the manifest check fails, keep releases paused and reconcile the reviewed revision.
   If the application fails, [roll back the release](roll-back-a-release.md).
