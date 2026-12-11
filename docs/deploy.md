# Deploy CareerOS on one server

This runs CareerOS on one Linux server (Stage 0: one Oracle Always Free ARM VM), for the two founders only.

How a visit travels: your browser → Cloudflare (HTTPS, login check) → the tunnel → the `api` container →
the `postgres` container. Two more containers work in the background: the `worker` (reads job boards, sends alert
emails), the `scheduler` (decides what is due) and the `relay` (passes live updates on to open pages). The tunnel connects **out** from the server to Cloudflare, so the server opens no port to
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
| Send sign-in and alert emails | An email provider that gives SMTP settings (host, port, user, password) | often $0 for small volume |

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
sudo apt install age              # encrypts the backups (key in step 5, backups in step 10)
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
5. Let machines reach the few paths they need. Some callers cannot log in to Cloudflare: a mail program that
   unsubscribes in one click, and the browser extension swapping its sign-in code for a token. For each path below,
   add one more **self-hosted** app on `app.<your-domain>` with that path, and give it one policy: action **Bypass**,
   include **Everyone** ([policy actions](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/)).
   The more specific path wins ([app paths](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/app-paths/)),
   so the rest of the app still asks for the login. Each of these paths checks
   its own secret in the app, so the bypass does not open anything else:

   | Path | Who calls it | What the app checks |
   |---|---|---|
   | `/api/v1/notifications/unsubscribe` | mail programs (one-click unsubscribe) | the secret token in the link |
   | `/oauth/token` | the browser extension | the sign-in code, PKCE and DPoP proof |
   | `/oauth/revoke` | the browser extension | the token being revoked |
   | `/.well-known/oauth-authorization-server` | the browser extension | nothing: public sign-in settings |

   Do **not** bypass `/oauth/authorize`: a person signs in there and clicks Allow, so the login check stays.
   Do not bypass the web page `/unsubscribe` either: the "Stop these emails" link in a mail opens it, the person
   logs in to Cloudflare once, and the page then unsubscribes them with their own session. Only the mail program's
   one-click call to `/api/v1/notifications/unsubscribe` needs the bypass.
   When the Claude (MCP) link lands, also bypass `/mcp` and `/.well-known/oauth-protected-resource/mcp` (they accept
   only an MCP token). After go-live, try the extension end to end; if Access blocks its other calls, write down what
   you saw and decide with Phanindra.
6. SSL/TLS → Edge Certificates: turn on **Always Use HTTPS** and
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
openssl rand -hex 32              # run once per password and for CAREEROS_SECRET_KEY; paste each into .env
openssl rand -base64 32           # once, for CAREEROS_DATA_KEY
openssl rand -base64 32           # once more, for CAREEROS_LEGAL_LOG_KEY (a different value)
nano .env                         # fill every value (the public age1... key too); never commit it
```

Every line in `.env.example` has a comment saying what it is. The ones that matter most:

- **`CAREEROS_DATA_KEY`** locks every person's resume and work status. **Keep a copy in your password manager.**
  If it is lost or changed, those resumes and work statuses can never be read again, not even from a backup.
- **`CAREEROS_LEGAL_LOG_KEY`** locks the IP addresses in the legal log (kept 1 year). It must differ from the data key.
  **Keep a copy too**: losing it makes the legal log's addresses unreadable.
- `CAREEROS_PUBLIC_URL` and `CAREEROS_API_URL`: both `https://app.<your-domain>` (one address for the app and the API).
- `CAREEROS_ALLOWED_EMAILS`: the two founders' emails. Empty means nobody can sign in.
- `CAREEROS_SMTP_*` and `CAREEROS_MAIL_FROM`: from your email provider. Without them the API will not start.
- `CAREEROS_GOOGLE_CLIENT_ID` and `CAREEROS_GOOGLE_CLIENT_SECRET`: the Google OAuth client, for "Sign in with Google"
  and Gmail connect. In Google Cloud, add both redirect addresses to that client:
  `https://app.<your-domain>/auth/google/callback` and `https://app.<your-domain>/api/v1/mail/callback/google`.
  Empty means no Google button. `CAREEROS_GMAIL_ALLOWED_EMAILS`: who may connect Gmail; empty means nobody.
- One password per database role (`APP_`, `MIGRATOR_`, `QUEUE_`, `INGEST_`, `RELAY_DB_PASSWORD`): each process logs in as its own
  role, and none of them as the superuser.

## 7. Start

```sh
cd ~/careeros-app/infra
API_TAG=$(git rev-parse --short HEAD) docker compose up -d --build
```

The first build takes several minutes on the ARM VM. Each image gets the git commit as its tag, so you can go back.

Every `up` runs these in order, by itself: `postgres` → `db-setup` (creates the database roles and sets their
passwords; safe to repeat) → `migrate` (database changes, as the `careeros_migrator` role; does nothing when there are
none) → `api`, `worker`, `scheduler`, `relay` → `cloudflared`. If `db-setup` or `migrate` fails, the rest does not start:
`docker compose logs db-setup migrate` shows why.

## 8. Check health

```sh
docker compose ps                  # api, postgres, cloudflared "healthy"; worker, scheduler, relay "Up"
docker compose logs --tail 50 api worker scheduler relay   # look for errors
```

In your browser open `https://app.<your-domain>/api/v1/health`. After the Cloudflare login you see `{"status":"ok",...}`.
The Cloudflare tunnel page should say **Healthy**.

Live updates (`/api/v1/live`) are one long-open answer per page. The API sends a ping every 15 s (inside Cloudflare's
100 s wait) with `Cache-Control: no-cache` and `X-Accel-Buffering: no`, so nothing holds it back. Do not add a cache,
compression or "buffer the response" rule for that path at Cloudflare.

## 9. Add job boards

The worker reads only boards you add. One board (Greenhouse, Lever, Ashby and Workday links work):

```sh
cd ~/careeros-app/infra
docker compose run --rm worker python -m careeros_api.worker_main add-board https://jobs.lever.co/<company> --company "Name"
```

The starter list (263 boards) in one go (the list is not in the image, so it is lent to this one run):

```sh
docker compose run --rm -v "$PWD/seed:/seed:ro" worker python -m careeros_api.worker_main add-boards /seed/boards.json
```

**Loaded the starter list before 10 Dec 2026?** Load it again with the same command. Boards you
already have are left as they are, but for each company the list now reads from its own careers
site (Adobe, Amgen, BlackRock, Cisco, CVS Health, Fiserv, Fidelity Investments, Mastercard and Micron
Technology) the old Workday board is paused (never deleted) with the note "Paused: replaced by the
careers site (10 Dec)". Only list rows marked `"replaces": "workday"` do this. Running it again
changes nothing. A new install needs nothing. Known limit: the paused board's jobs are not closed
(someone may have saved one, and a job that moved must never say "Closed"), so its old Workday
copies stay listed; requisition grouping should show them as copies of the careers-site postings.

## 10. Back up and restore

Back up now: `~/careeros-app/infra/backup.sh`. Each backup is two encrypted files:

- `careeros-<date>.dump.age`: the whole database except the person keys, in `~/careeros-backups/daily`
  (newest 7) and `~/careeros-backups/weekly` (newest 4).
- `careeros-keys-<date>.dump.age`: only the person keys, in `~/careeros-backups/daily-keys` (newest 7, never a
  weekly copy). Keeping keys only a week is what makes a deleted person's data unreadable in every backup
  within 7 days (CO-PRIV-04, docs/decisions/keys-out-of-backups.md).

**A restore needs a main file AND the newest keys file.** Without a keys file from the last 7 days, no main
file opens anyone's resume or work status, the weekly ones too. So copy `daily-keys` off the VM as well (the
`scp` line below copies the whole folder). Keep an old master key (`CAREEROS_DATA_KEY`) until the last keys
file made with it is older than 7 days. The plain dump never touches the disk. Every night: `crontab -e` and
paste the cron line from the top of `backup.sh`.

Backups written before 10 Dec 2026 still hold the keys inside the main file until they age out (up to 4 weeks
for a weekly file).

A backup on the VM is lost with the VM, so copy the files to your Mac: `scp -r ubuntu@<vm-ip>:careeros-backups ~/`.
A second copy in Cloudflare R2 is planned but not built yet.

Restore. The key stays on your Mac: the Mac opens the file and sends the plain dump straight into the server's database
through SSH, so the plain dump is never saved anywhere. This **replaces** everything in the database with the backup,
so take a fresh backup first. Stop everything that writes to the database (the worker and the scheduler too), or
the restore can stall on their locks and their new rows can mix with the restored ones.

```sh
ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose stop api worker scheduler cloudflared'
age -d -i ~/careeros-backup-key.txt ~/careeros-backups/daily/careeros-2026-12-09.dump.age |
  ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose exec -T postgres sh -c \
    "pg_restore -U \$POSTGRES_USER -d \$POSTGRES_DB --clean --if-exists --single-transaction"'
# Then the NEWEST keys file (data only), and shred again every key deleted since it was made:
age -d -i ~/careeros-backup-key.txt ~/careeros-backups/daily-keys/<newest>.dump.age |
  ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose exec -T postgres sh -c \
    "pg_restore -U \$POSTGRES_USER -d \$POSTGRES_DB --data-only --disable-triggers --single-transaction"'
ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose cp restore-keys.sh postgres:/tmp/ &&
  docker compose exec -T postgres sh -c "bash /tmp/restore-keys.sh postgresql://\$POSTGRES_USER@/\$POSTGRES_DB"'
ssh ubuntu@<vm-ip> 'cd careeros-app/infra && docker compose start api worker scheduler cloudflared'
```

The keys file is newer than the main file, so it can hold keys of people who signed up after the main file;
`--disable-triggers` lets those rows in past the person link, and `restore-keys.sh` removes them. It prints
`keys without a person removed: N` and `keys shredded again: N`, and stops with an error if any deleted person
still has a key: then do not start the app; ask for help.

Known gap: an account erased after the main file was made comes back with that restore (its account row and
its plain columns). Its sealed data stays unreadable, because the newer keys file has no key for it, but
erase it again by hand until the deletion list is replayed automatically (docs/decisions/keys-out-of-backups.md).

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

Roll back to an earlier image (`docker image ls careeros-api` lists the tags; each tag is a git commit). First check
whether the bad update changed the database:

```sh
cd ~/careeros-app && git diff --quiet <old-tag> HEAD -- apps/api/migrations && echo "no database change"
```

- **No database change:** start the old image.

  ```sh
  cd ~/careeros-app/infra && API_TAG=<old-tag> docker compose up -d --no-build
  ```

- **The database changed:** the old image cannot start on the newer database. Its `migrate` step does not know the
  new migration, fails, and then `api`, `worker` and `scheduler` never start. So restore the backup you took just
  before the update first (step 10, but skip its last `start` line), then start the old image with the command above.
  Anything written since that backup is lost.
