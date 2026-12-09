# Deploy CareerOS on one server

This runs CareerOS on one Linux server (Stage 0: one Oracle Always Free ARM VM), for the two founders only.

How a visit travels: your browser → Cloudflare (HTTPS, login check) → the tunnel → the `api` container →
the `postgres` container. The tunnel connects **out** from the server to Cloudflare, so the server opens no port to
the internet. Example: you open `https://app.example.com/jobs`; Cloudflare checks your email login, then sends the
request down the tunnel to the API, which answers with the web app.

Files: `infra/compose.yaml` (the containers), `infra/.env.example` (settings), `infra/docker/api.Dockerfile`
(the API image, which also holds the built web app), `infra/backup.sh` (backups).

## What needs your own accounts

| Step | Account | Cost |
|---|---|---|
| Create the VM | Oracle Cloud (Visa or Mastercard at sign-up) | $0 inside the free limits |
| Domain, tunnel, login check | Cloudflare (domain at Cloudflare Registrar) | about $10.46 a year for a `.com` |
| Get the code on the server | GitHub (a read-only deploy key for `careeros-app`) | $0 |

Nobody else can do these steps for you. Everything after them is commands on the server.

## 1. Create the VM (your Oracle account)

1. Sign up at Oracle Cloud. Pick the **home region** with care: free VMs live only there, and you cannot change it.
2. Compute → Instances → Create instance ([guide](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm)).
   - Image: Ubuntu (newest LTS). Shape: **VM.Standard.A1.Flex** (Ampere ARM).
   - Size: what the free tier allows today. Oracle's page says 4 cores and 24 GB; a July 2026 news report says it was
     cut to 2 cores and 12 GB. Check the [free limits page](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).
     The stack's limits add up to under 11 GB, so either size works.
   - Add your SSH public key. Boot disk: 100 GB.
3. Do **not** add any inbound rule. Only SSH (port 22) is open by default; if you can, allow it from your home IP only.
4. Note: Oracle may take back a free VM that stays almost idle for 7 days. Your real protection is the off-server backup
   copy in step 10.

## 2. Install Docker

SSH in (`ssh ubuntu@<vm-ip>`) and follow Docker's
[Ubuntu install guide](https://docs.docker.com/engine/install/ubuntu/) ("Install using the apt repository"). Then:

```sh
sudo usermod -aG docker "$USER"   # log out and in again after this
docker compose version            # must print a version
sudo apt install age              # encrypts the backups (step 9)
```

## 3. Get the code (your GitHub account)

Add a read-only [deploy key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys)
for `careeros-labs/careeros-app`, then `git clone git@github.com:careeros-labs/careeros-app.git ~/careeros-app`.

## 4. Get a Cloudflare Tunnel token (your Cloudflare account)

1. Add your domain to Cloudflare. Then Zero Trust → Networks → Tunnels → **Create a tunnel** → Cloudflared, name it
   `careeros` ([guide](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/)).
2. Copy the **token**: the long text after `--token` in the install command. Do not run that command; Docker runs
   cloudflared for you. The token is a password: keep it only in `infra/.env`.
3. Public hostname: subdomain `app`, your domain, service type **HTTP**, URL **`api:8000`**.
4. Login check: Zero Trust → Access → Applications → add a **self-hosted** app for `app.<your-domain>` with a rule that
   lets in only the two founders' emails ([guide](https://developers.cloudflare.com/cloudflare-one/applications/configure-apps/self-hosted-apps/)).
5. SSL/TLS → Edge Certificates: turn on **Always Use HTTPS** and
   [HSTS](https://developers.cloudflare.com/ssl/edge-certificates/additional-options/http-strict-transport-security/).

## 5. Make the backup key (on your Mac)

Backups are encrypted with [age](https://github.com/FiloSottile/age). The server gets only the **public** key, so a
stolen server or backup file shows nothing. The **private** key stays on your Mac.

```sh
brew install age
age-keygen -o ~/careeros-backup-key.txt   # prints "Public key: age1..."; copy that line's age1... value
chmod 600 ~/careeros-backup-key.txt
```

Save `careeros-backup-key.txt` in your password manager and give Achyuth a copy. **If every copy of this key is lost,
every backup is lost too**: nobody can open them.

## 6. Fill in the settings

```sh
cd ~/careeros-app/infra
cp .env.example .env && chmod 600 .env
openssl rand -hex 32              # run once per password, paste each into .env
nano .env                         # fill every value (the public age1... key too); never commit it
```

## 7. Start

```sh
cd ~/careeros-app/infra
API_TAG=$(git rev-parse --short HEAD) docker compose up -d --build
```

The first build takes several minutes on the ARM VM. Each image gets the git commit as its tag, so you can go back.

## 8. Check health

```sh
docker compose ps                  # api, postgres, cloudflared: all "healthy"
docker compose logs --tail 50 api  # look for errors
```

In your browser open `https://app.<your-domain>/api/v1/health`. After the Cloudflare login you see `{"status":"ok",...}`.
The Cloudflare tunnel page should say **Healthy**.

## 9. Run migrations (when they land)

Today the API has no database tables yet. When the database layer is merged, its PR adds the exact commands. The shape:
take a backup (step 10), create the database roles from that PR's roles file, give `careeros_app` the password from
`APP_DB_PASSWORD`, then uncomment the `migrate` service in `compose.yaml` and run
`docker compose run --rm migrate`. Migrations run as their own `careeros_migrator` role, never as the API.
Uncomment `worker` and `scheduler` the same way when the worker lands.

## 10. Back up and restore

Back up now: `~/careeros-app/infra/backup.sh`. Each backup is one encrypted file (`careeros-<date>.dump.age`) in
`~/careeros-backups/daily` (newest 7) and `~/careeros-backups/weekly` (newest 4). The plain dump never touches the disk.
Every night: `crontab -e` and paste the cron line from the top of `backup.sh`.

A backup on the VM is lost with the VM, so copy the files to your Mac: `scp -r ubuntu@<vm-ip>:careeros-backups ~/`.
A second copy in Cloudflare R2 is planned but not built yet.

Restore. The key stays on your Mac: the Mac opens the file and sends the plain dump straight into the server's database
through SSH, so the plain dump is never saved anywhere. This **replaces** everything in the database with the backup,
so take a fresh backup first.

```sh
ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose stop api cloudflared'
age -d -i ~/careeros-backup-key.txt ~/careeros-backups/daily/careeros-2026-12-09.dump.age |
  ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose exec -T postgres sh -c \
    "pg_restore -U \$POSTGRES_USER -d \$POSTGRES_DB --clean --if-exists --single-transaction"'
ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose start api cloudflared'
```

Once a month, check on your Mac that the newest backup really opens (needs Postgres tools: `brew install postgresql@18`):

```sh
age -d -i ~/careeros-backup-key.txt ~/careeros-backups/daily/<newest>.dump.age | pg_restore --list | head
```

It prints a list of tables. An error means the backups are broken: fix that before anything else.

## 11. Update and roll back

Update:

```sh
cd ~/careeros-app && git pull
infra/backup.sh
cd infra && API_TAG=$(git rev-parse --short HEAD) docker compose up -d --build
```

Roll back to an earlier image (`docker image ls careeros-api` lists the tags):

```sh
cd ~/careeros-app/infra && API_TAG=<old-tag> docker compose up -d --no-build
```

If the bad update also changed the database, restore the backup you took before it (step 10).
