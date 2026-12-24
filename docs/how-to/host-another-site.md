# Host another site on the same server

This guide shows you how to put a second web app behind the curriculum server's Caddy, with its own
domain and certificate. You need a server that already runs the curriculum stack, and the other app
as a Docker image. The examples use a site called `bakery` that listens on port 8080.

1. **Create the directories**, as root:

   ```bash
   install -d -o deploy -g deploy -m 755 /srv/caddy/sites /srv/bakery
   ```

2. **Write the app's own compose file**, `/srv/bakery/docker-compose.yml`. Only the web container
   joins `edge`. Give it a name on that network that no other site uses, and publish no ports:

   ```yaml
   services:
     web:
       image: example/bakery:1.0
       restart: unless-stopped
       env_file: .env
       mem_limit: 512m
       networks:
         default:
         edge:
           aliases:
             - bakery-web

   networks:
     edge:
       external: true
   ```

   If the app has a database, add it as another service without a `networks` entry. It then stays on
   the app's private network.

3. **Start it**, as `deploy`:

   ```bash
   cd /srv/bakery && docker compose up -d
   ```

4. **Point the domain at the server** with a DNS A record. Don't add an AAAA record:
   the server only listens on IPv4.

5. **Write the site file**, `/srv/caddy/sites/bakery.caddy`:

   ```
   bakery.example.com {
     encode zstd gzip
     reverse_proxy bakery-web:8080
   }
   ```

   ```bash
   chmod 644 /srv/caddy/sites/bakery.caddy
   ```

6. **Validate, then reload**:

   ```bash
   cd /srv/curriculum
   C="docker compose --env-file .deploy.env exec -T caddy"
   $C caddy validate --config /etc/caddy/Caddyfile && $C caddy reload --config /etc/caddy/Caddyfile
   ```

   If validation fails, fix or remove the file straight away. Caddy can't restart while an invalid
   file is there, and that takes every site down.

7. **Check both sites**:

   ```bash
   curl -sI https://bakery.example.com/ | head -3
   curl -sI https://<curriculum-domain>/ | head -3
   ```

To take the site down, delete its site file, repeat step 6, then run `docker compose down` in
`/srv/bakery`.

Networks, mounts and permissions: [Server reference](../reference/server.md#networks).
