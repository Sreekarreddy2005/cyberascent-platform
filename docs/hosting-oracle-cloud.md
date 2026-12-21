# Hosting the portal on Oracle Cloud (free, always on)

The portal runs on a free Oracle Cloud server instead of the laptop. The client team (Nikitha, Uma, Srinivas) signs
in from any laptop with password + 2FA, at any time, and the laptop can be off.

**What this is not:** it is not the production go-live. The server runs with `CA_ENV=staging`, where the platform
**cannot write to cyberascent.com** whatever any flag says (`app/connectors/website.py`). Blog publishing and SEO
changes stay off until the website deployment is separately approved (`docs/production-deployment-plan.md`).

**Before you start:** the client's written OK to host the dashboard on Oracle Cloud. The server will hold their
Search Console/GA4 access and their marketing data, so new infrastructure needs their approval even when it is free.
A one-line email is enough.

Time: about 1 hour, most of it waiting for installs. Steps marked **[You]** need your own account or browser;
**[Script]** steps are one command each.

| What you get (Always Free) | Our use |
|---|---|
| Ampere ARM server, up to 4 CPU / 24 GB memory | portal, database, worker, AI models |
| 200 GB disk in total | 100 GB boot disk |
| 10 TB outbound traffic a month | a few GB |
| HTTPS certificate | free from Let's Encrypt, renewed automatically by Caddy |

---

## Part A: the Oracle account and the server (browser)

### 1. Create the account [You]

1. Go to **oracle.com/cloud/free** → *Start for free*.
2. Use an email you control long term (ideally a CyberAscent or Infihive address the client knows about).
3. **Home region: pick carefully, it cannot be changed.** Choose *India South (Hyderabad)* or *India West (Mumbai)*
   (close to the team). If the server step later says "out of capacity" for weeks, a new account in another region
   is the fix, so do not worry too much.
4. Card verification: a small hold that is released. Always Free resources are never charged as long as the account
   stays on the Free Tier. **Do not click "Upgrade to Pay As You Go"** unless you decide to later.
5. Safety net: *Billing & Cost Management → Budgets → Create budget*, amount **1 USD**, alert to your email. If
   anything ever starts costing money, you hear about it at once.

### 2. Create the server [You]

*Menu (☰) → Compute → Instances → Create instance*

| Field | Value |
|---|---|
| Name | `ca-platform` |
| Image | *Change image* → **Canonical Ubuntu 24.04** |
| Shape | *Change shape* → **Ampere** → **VM.Standard.A1.Flex**, **4 OCPUs, 24 GB memory** (shows "Always Free-eligible") |
| Networking | *Create new virtual cloud network* and *new public subnet* (the defaults); **Assign a public IPv4 address: Yes** |
| SSH keys | **Generate a key pair for me** → **Save private key** (and the public key). You cannot download it again later |
| Boot volume | *Specify a custom boot volume size*: **100 GB** |

*Create*. After 1–2 minutes the state is **Running**. Write down the **Public IP address** from the instance page.

"Out of host capacity" is common for free ARM servers: try again later (early morning works best), try another
*Availability domain* in the same form, or take 2 OCPU / 12 GB for now (enough; it can be resized later).

### 3. Open the web ports [You]

On the instance page: *Primary VNIC → Subnet* link → *Security* (or *Security Lists*) → *Default Security List* →
*Add Ingress Rules*, twice:

| Source CIDR | IP protocol | Destination port |
|---|---|---|
| `0.0.0.0/0` | TCP | `80` |
| `0.0.0.0/0` | TCP | `443` |

Port 22 (SSH) is already open, key-only. Nothing else is opened: the database and the AI models are never reachable
from outside.

### 4. Save the key on the Mac [You]

```bash
mv ~/Downloads/ssh-key-*.key ~/.ssh/ca-oracle.key
chmod 600 ~/.ssh/ca-oracle.key
ssh -i ~/.ssh/ca-oracle.key ubuntu@<PUBLIC_IP>      # answer "yes" once; then type: exit
```

Keep a copy of the key in your password manager. Without it you cannot reach the server.

---

## Part B: install the platform (Mac terminal)

Set two shortcuts in the terminal (replace the IP):

```bash
cd ~/Projects/cyberascent-platform
H=ubuntu@<PUBLIC_IP>; K=~/.ssh/ca-oracle.key
```

### 5. Send the code and the keys [Script]

```bash
sh scripts/hosted/send_to_server.sh $H $K code
sh scripts/hosted/send_to_server.sh $H $K secrets
```

- `code`: the repository without `.env`, `secrets/`, `data/`, `backups/` (they are git-ignored and never travel).
- `secrets`: the 2FA encryption key (the existing logins' 2FA needs it; it is replaced in step 9), the Google
  service-account key, and the research API keys (Bing, PageSpeed) from `.env`. Nothing is printed.
  Recommended: give the server its own Google key. Google Cloud console → *IAM & Admin → Service accounts →
  ca-platform-reader → Keys → Add key → JSON*, then send it with
  `GOOGLE_KEY=~/Downloads/<file>.json sh scripts/hosted/send_to_server.sh $H $K secrets` and delete the download.

### 6. Prepare the server [Script]

```bash
ssh -i $K $H 'sh ca-platform/scripts/hosted/server_setup.sh <PUBLIC_IP>'
```

It opens 80/443 in the server's own firewall (Oracle's Ubuntu blocks them by default, in addition to step 3),
installs Docker, writes `.env` with **new** database passwords (never the laptop's), adds the API keys, sets the
portal address to `https://<ip-with-dashes>.sslip.io`, and schedules the nightly backup. It prints the address.

### 7. Move the data across [Script]

Stop the laptop's background worker first, so nothing changes on the laptop after the copy (from now on the
server is the one that runs the weekly jobs; two copies must not both crawl the site and pull Google data):

```bash
docker compose stop worker
sh scripts/hosted/send_to_server.sh $H $K data
```

### 8. Start it on the server

```bash
ssh -i $K $H
cd ca-platform
sh scripts/hosted/restore_on_server.sh        # loads the copy into the new database; prints "users 4"
docker compose up -d --build                  # first build on the ARM server: about 5 minutes
docker compose exec ollama ollama pull qwen3.5:9b
docker compose exec ollama ollama pull ministral-3:8b
docker compose ps                             # db, web, worker healthy; caddy, ollama up
```

Open the address from step 6 in a browser: the sign-in page appears with a valid padlock (the certificate takes
up to a minute on first start). Sign in with your admin account and 2FA as on the laptop.

### 9. Security tidy-up on the server

```bash
# a new 2FA encryption key that exists only on the server; the old (laptop) one is then removed
docker compose run --rm --no-deps -v "$PWD/secrets:/srv/keys" -e CA_TOTP_KEY_FILE=/srv/keys/totp-keys.json \
  web python -m app.cli rotate-totp-key            # prints the new (active) key id
# key ids are not secret; the old one is the id that is not active
sudo python3 -c "import json; d = json.load(open('secrets/totp-keys.json')); print('active:', d['active'], '| all:', list(d['keys']))"
docker compose run --rm --no-deps -v "$PWD/secrets:/srv/keys" -e CA_TOTP_KEY_FILE=/srv/keys/totp-keys.json \
  web python -m app.cli retire-totp-key <OLD_KEY_ID>
docker compose restart web worker

# the end-to-end test login has no place on a public server
docker compose exec db psql -U ca -d ca_platform -c \
  "UPDATE users SET is_active = false WHERE email = 'e2e-approver@local.test'"
```

Sign in once more to check 2FA still works after the key change.

### 10. Accounts for the client team

```bash
docker compose exec web python -m app.cli create-user <nikitha's email> "Nikitha <surname>" executive
```

It asks for a password (12+ characters) twice; nothing is shown. Roles:

| Role | Can |
|---|---|
| `executive` | view dashboards, search and SEO results; approves nothing |
| `marketing_owner` | everything above, plus approving blog posts, SEO tickets and lessons (Uma and Srinivas have this) |

Uma and Srinivas already exist (copied from the laptop). If they never received their passwords, set new ones:
`docker compose exec web python -m app.cli set-password <email>`.

Send each person: the address, their email as the login, and their password **through a separate channel** (a phone
call or a direct message, not the same email as the link). At first sign-in each one scans a QR code with an
authenticator app (Google Authenticator, Microsoft Authenticator, 1Password).

---

## Part C: keep it healthy

### 11. Backups

- **Nightly** at 02:30 UTC on the server (`scripts/backup_platform.sh`, 14 kept, checked with `pg_restore --list`).
- **Off the server** (a dead disk takes the nightly dumps with it). Two free options, do at least one:
  - Oracle: *Storage → Block storage → Boot volumes → ca-platform → Create boot volume backup* after setup and
    then monthly (5 backups are free).
  - Weekly copy to the Mac:
    ```bash
    f=$(ssh -i $K $H 'ls -1t ca-platform/backups/*.dump | head -1')
    scp -i $K "$H:$f" "$H:$f.sha256" ~/Projects/cyberascent-platform/backups/
    ```
- Keep in the password manager: the SSH key, and a copy of the server's `.env` and `secrets/` (they are not in the
  dumps). `ssh -i $K $H 'sudo tar -czf - -C ca-platform .env secrets' > ~/ca-server-secrets-$(date +%F).tgz`,
  then move that file into the password manager and delete it from the Mac.

### 12. Know when it is down (free)

**UptimeRobot** (free plan): a monitor on `https://<address>/healthz` every 5 minutes, alerts by email. A server
that is down cannot send its own alert. The portal's own alerts (worker stalled, disk, dead jobs) work as on the
laptop.

### 13. Updating the server later

From the Mac after a change: `sh scripts/hosted/send_to_server.sh $H $K code`, then on the server
`cd ca-platform && docker compose up -d --build`. Migrations run automatically. (Files deleted from the repository
are not deleted on the server by this; that only matters if a deleted file was still used.)

### 14. A proper name instead of sslip.io (optional)

`portal.cyberascent.com` needs one DNS record in the domain's zone (cPanel → Zone Editor → *A record*,
`portal` → the server IP). That is a change to the client's domain, so the client or their maintainer adds it. Then
on the server: set `CA_PORTAL_DOMAIN=portal.cyberascent.com` in `.env` and `docker compose up -d caddy`.

---

## What the client team will see and should know

- A small "staging environment" tag in the portal: correct, this is the preview, not the go-live.
- Approving an SEO ticket or a blog post is recorded, but nothing is applied to cyberascent.com from this server;
  the action ends with a clear "disabled: needs approval" message. Publishing starts only after the go-live.
- The weekly site crawl now comes from the server's address. If the host's firewall (Imunify360) challenges it,
  the Site health page shows errors: the fix is the allow-listing already planned for go-live (host support ticket).
- AI writing runs on the server's processor, without the Mac's GPU: an article takes noticeably longer (estimate
  1–2 hours instead of ~16 minutes). It runs in the background.
- Oracle may reclaim an Always Free server that sits almost idle for 7 days (CPU, network and memory all under
  20%). The weekly jobs and the loaded model normally prevent that; if it ever happens, the off-server backup
  (step 11) restores everything on a new server with steps 2–8.

## If something goes wrong

| Symptom | Check |
|---|---|
| Browser cannot connect | Step 3 rules present; `sudo iptables -L INPUT -n` shows 80 and 443 ACCEPT before REJECT |
| Certificate error | `docker compose logs caddy`: ports 80 and 443 must be reachable from the internet for Let's Encrypt |
| "502 Bad Gateway" | `docker compose ps`; `docker compose logs web` |
| 2FA codes rejected for everyone | The server's clock: `timedatectl` (should say synchronized) |
| Someone lost their phone | `docker compose exec web python -m app.cli reset-2fa <email>` |
| Disk filling | `df -h`; `docker image prune -f`; the backup count `KEEP` in the cron line |
