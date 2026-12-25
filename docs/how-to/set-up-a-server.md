# Set up a new server with HTTPS

Use a fresh Debian or Ubuntu host with a DNS name and an independently managed HTTPS
proxy. Apply the provider firewall policy before publishing containers. Allow HTTP and
HTTPS to the proxy and SSH from approved operator and release sources. Keep the application
ports 3000 and 8181 closed to public traffic. Docker-published ports can bypass ufw rules.

1. From a reviewed checkout on the host, preview the app installation and run it as root.
   Substitute your domain. If you use the release workflow, supply the public key with
   `--ci-public-key ./ci_deploy.pub` on both commands.

   ```bash
   deploy/bootstrap.sh --dry-run --domain school.example.com
   deploy/bootstrap.sh --domain school.example.com
   ```

2. Have the proxy operator provide the dedicated Docker network `curriculum-edge`. For a
   standalone host with a host-side proxy, create the network once with
   `docker network create curriculum-edge`.

3. In `/srv/curriculum/.env`, check that `AUTH_ALLOWED_HOSTS` matches the domain,
   `AUTH_REQUIRED=1` and `COOKIE_SECURE=1`. Set `OPENROUTER_API_KEY` for plan generation.

4. Run the installed command as the deploy user with the full 40-character commit SHA of a
   published image and the manifest digest from a clean checkout of that release.

   ```bash
   release=$(git rev-parse HEAD)
   digest=$(sha256sum deploy/docker-compose.yml)
   sudo -u deploy /usr/local/sbin/curriculum-deploy.sh "$release" "${digest%% *}"
   curl -fsS http://127.0.0.1:3000/api/health
   ```

5. Configure DNS and HTTPS for the domain. For a host-side proxy, use
   [the proxy example](turn-on-login.md#if-you-run-your-own-proxy). For a container proxy,
   attach it to `curriculum-edge` and substitute `curriculum-app:3000` for the upstream.
   Keep the proxy's certificate storage independent of the app.

6. Create the first account and confirm HTTPS requires login. Replace the example user and domain.
   The final command should return `401`.

   ```bash
   cd /srv/curriculum
   docker compose --env-file .deploy.env exec -u appuser app python -m auth create-user <username>
   curl -sS -o /dev/null -w '%{http_code}\n' https://school.example.com/api/students
   ```

7. If you use CI, configure the [release secrets](../reference/server.md#release-controls)
   and confirm the release image repository matches the installed deployment command.
   [Verify the visitor address](check-visitor-address.md). Once the proxy handoff is
   approved, set the repository variable `CURRICULUM_APP_ONLY_READY` to exactly `true`.
   Verify the public site after the first release.

[Run the worker and turn the weekly loop on](run-the-worker.md).
