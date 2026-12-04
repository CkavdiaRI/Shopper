# ShopNest on AWS: Deploy Both Services by Hand

Elastic Beanstalk did six jobs for you without logging in. Here you do them by hand: EC2 server with both ShopNest services (auth on 8001, catalog on 8000), nginx on port 80, RDS MySQL behind, plus a disk, a restored snapshot and a machine image. Then you delete everything.

**Architecture:** laptop → server via port 22 (SSH) and port 80 (web). nginx on the server hands each request to auth or catalog. Both talk to the database, which opens for the server only.

## Before you start

- Folders `user-auth-service` and `product-catalog-service` (some copies spell it `product-catalogue-service` — use yours), each with `app`, `migrations`, `alembic.ini`, `requirements.txt`. Check: `ls user-auth-service product-catalog-service`
- Laptop: MySQL, `curl`, `jq`, `ssh`, `scp`, `tar`. Windows: WSL or Git Bash for every command.
- AWS account, Free plan.

**Cost:** server + DB ≈ 4¢/hour ≈ $29/month if left on. Never end a session without the clean-up section.

**Words:** **EC2** computer rented by the hour. **EBS** disk for EC2 (not memory, not Beanstalk). **RDS** database AWS runs for you (endpoint + user). **Security group** firewall rule list. **Snapshot** photo of a disk. **AMI** photo of the root disk, for starting identical machines. **venv** private package box per app. **systemd** starts programs at boot, restarts after crash. **nginx** reverse proxy on port 80.

---

## Part 1: Create the database (first — takes 10–15 min)

1. RDS → **Create database**. New accounts open on Aurora (PostgreSQL) — click **MySQL** first.
2. **Easy create**, size **Free tier**, name `shopnest-db`, user `admin`.
3. **Self managed** + **Auto generate password**. Password shows **once** — save it to a private note.
4. Leave the rest. **Create database**.

Defaults worth noting: Public access **No**, firewall group **default**, automatic backups **on**. Status: *Creating → Configuring → Backing-up → Modifying → Available*. Start Part 2 while waiting.

## Part 2: Create the server

1. EC2 → **Launch instance**. Name `shopnest-server`, keep **Amazon Linux 2023** (login user `ec2-user`), instance type **t3.small** (2 cores, 2 GiB, ~2¢/hour).
2. **Key pair → Create new key pair**: `shopnest-key`, RSA, `.pem`. Move the download into a home folder — `mkdir -p ~/aws`. AWS keeps no copy: lose the file = locked out forever.
3. **Network settings → Edit**: group name `shopnest-app-sg`. SSH rule: replace the Anywhere default with **Custom**, your public IPv4 + `/32` (`curl -s https://checkip.amazonaws.com`). Never the **My IP** button — it often fills IPv6 with colons, and the machine has IPv4 only. Add rule: type **HTTP**, source **Anywhere**.
4. **Launch instance**, wait for **Running**. Note the **public IPv4** and **Availability Zone** (e.g. `us-east-1c`) — the zone is needed for the disk.

## Part 3: Log in

```bash
chmod 400 ~/aws/shopnest-key.pem
ssh -i ~/aws/shopnest-key.pem ec2-user@YOUR-PUBLIC-IP
```

SSH refuses world-readable keys; type `yes` on the first prompt. Then:

```bash
cat /etc/os-release | head -3
free -m
python3 --version
python3.14 --version
```

Amazon Linux 2023, ~1900 MB RAM, Python 3.9, no 3.14. System Python stays; you install 3.14 next to it.

## Part 4: Open the door of the database

Key idea: the database opens to a **group**, not an address.

1. RDS → Databases → `shopnest-db` → copy the **Endpoint** (ends `.rds.amazonaws.com`).
2. EC2 → Security groups → **Create**: name `shopnest-db-sg`, rule type **MYSQL/Aurora** (port 3306 auto-fills), **Source** = `shopnest-app-sg` from the list. The source is a badge, not a home address: a new machine wearing the badge gets in, nobody edits the list.
3. RDS → `shopnest-db` → **Modify** → Security group: remove **default**, add `shopnest-db-sg` → **Apply immediately**. Wait for **Successfully modified**.

Prove the laptop is locked out (any password works — the connection never gets that far):

```bash
mysql --connect-timeout=8 -h YOUR-ENDPOINT -u admin -pwrong -e 'select 1'
```

~8 s: `ERROR 2003 (HY000): Can't connect to MySQL server on 'YOUR-ENDPOINT:3306' (60)`. Not "wrong password" — the door is closed.

Connect from the server, which wears the badge:

```bash
sudo dnf install -y mariadb1011-client-utils
export ENDPOINT=YOUR-ENDPOINT
read -rs MYSQL_PWD; export MYSQL_PWD
```

`read -rs` stays blank on purpose — paste the ADMIN password, press Enter.

## Part 5: Schemas and a small user

Same server window:

```bash
APP_PWD=$(openssl rand -hex 16)
mysql -h $ENDPOINT -u admin <<SQL
SELECT VERSION() AS version, CURRENT_USER() AS who;
CREATE DATABASE shopnest_auth;
CREATE DATABASE shopnest_catalog;
CREATE USER 'shopnest_app'@'%' IDENTIFIED BY '$APP_PWD';
GRANT ALL PRIVILEGES ON shopnest_auth.* TO 'shopnest_app'@'%';
GRANT ALL PRIVILEGES ON shopnest_catalog.* TO 'shopnest_app'@'%';
SHOW DATABASES;
SQL
```

Expect `8.4.11`, `admin@%`, both new databases. Why not `admin` for the services? A hacked app would hand the attacker full admin. The machine generated `shopnest_app`'s password — nobody saw it. **Do not close this window yet**: `APP_PWD` lives in it.

## Part 6: Python and the code

Server:

```bash
sudo dnf install -y python3.14
python3.14 --version
sudo mkdir -p /opt/shopnest && sudo chown ec2-user:ec2-user /opt/shopnest
```

Laptop, in the folder holding both projects:

```bash
(cd user-auth-service && COPYFILE_DISABLE=1 tar czf ../auth.tgz --exclude=__pycache__ app migrations alembic.ini requirements.txt)
(cd product-catalog-service && COPYFILE_DISABLE=1 tar czf ../catalog.tgz --exclude=__pycache__ app migrations alembic.ini requirements.txt)
scp -i ~/aws/shopnest-key.pem auth.tgz catalog.tgz ec2-user@YOUR-PUBLIC-IP:/opt/shopnest/
```

~10 KB each: code, migrations, package list. **Never** `.env` (secrets) or `.venv` (huge, broken elsewhere). `COPYFILE_DISABLE` is Mac-only.

Server — unpack, venv per service (auth in front, catalog in background; ~30 s):

```bash
cd /opt/shopnest && mkdir auth catalog && tar xzf auth.tgz -C auth && tar xzf catalog.tgz -C catalog
(cd /opt/shopnest/catalog && python3.14 -m venv .venv && .venv/bin/pip install -q -r requirements.txt > /tmp/catalog-pip.log 2>&1 &)
cd /opt/shopnest/auth && python3.14 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
```

Python 3.14 because it has Linux wheels for every pinned package — no compiler.

## Part 7: Secrets in a locked file, and the tables

Env files replace Beanstalk's settings page. Password goes from variable straight into the file, never on screen:

```bash
sudo mkdir -p /etc/shopnest
sudo tee /etc/shopnest/auth.env > /dev/null <<ENV
DATABASE_URL=mysql+asyncmy://shopnest_app:$APP_PWD@$ENDPOINT:3306/shopnest_auth
GOOGLE_CLIENT_ID=not-used-on-this-server
GOOGLE_CLIENT_SECRET=not-used-on-this-server
SESSION_SECRET=$(openssl rand -hex 32)
ENV
sudo tee /etc/shopnest/catalog.env > /dev/null <<ENV
DATABASE_URL=mysql+asyncmy://shopnest_app:$APP_PWD@$ENDPOINT:3306/shopnest_catalog
SUPPLIER_BASE_URL=https://dummyjson.com
GROQ_API_KEY=not-used-on-this-server
AUTH_JWKS_URL=http://127.0.0.1:8001/.well-known/jwks.json
ENV
sudo chmod 600 /etc/shopnest/auth.env /etc/shopnest/catalog.env
ls -l /etc/shopnest
cat /etc/shopnest/auth.env
```

Expect `-rw-------` and then `Permission denied`: mode 600 = owner only, even `ec2-user` can't read. Password never typed, so shell history has nothing.

Tables — Alembic makes them with the service's own settings; brackets keep secrets out of the window:

```bash
for s in auth catalog; do (cd /opt/shopnest/$s && set -a && source <(sudo cat /etc/shopnest/$s.env) && set +a && .venv/bin/alembic upgrade head); done
unset APP_PWD
```

Expect `Running upgrade ... create users` (auth), four `Running upgrade` lines (catalog). Same command as at home — now against AWS.

## Part 8: A program in a terminal is not a service

Run the user service the home way. Window 1:

```bash
cd /opt/shopnest/auth && set -a && source <(sudo cat /etc/shopnest/auth.env) && set +a && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001
```

`INFO` lines end with `Uvicorn running on http://127.0.0.1:8001`. Window 2:

```bash
curl -s -o /dev/null -w 'HTTP %{http_code}\n' localhost:8001/.well-known/jwks.json
```

`HTTP 200`. **Close window 1 entirely** (not Ctrl+C — closing is the point), then window 2 again:

```bash
curl -s -o /dev/null -w 'HTTP %{http_code}\n' localhost:8001/.well-known/jwks.json
ss -ltn | grep 8001 || echo "nothing is listening on 8001"
```

`HTTP 000`, nothing listening. A terminal program belongs to that terminal: it dies on window close, crash, or reboot. You need an owner — **systemd**.

### The systemd unit file

```bash
sudo tee /etc/systemd/system/shopnest-auth.service > /dev/null <<'UNIT'
[Unit]
Description=ShopNest user service
After=network-online.target
Wants=network-online.target

[Service]
User=ec2-user
WorkingDirectory=/opt/shopnest/auth
EnvironmentFile=/etc/shopnest/auth.env
ExecStart=/opt/shopnest/auth/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
```

`User`/`WorkingDirectory` — who, from where (wrong dir → `ModuleNotFoundError`). `EnvironmentFile` — the locked file. `ExecStart` — the old Procfile line; `--host 127.0.0.1` = this machine only, nginx is the only public door. `Restart=on-failure` + `RestartSec=5` — dead program restarted after 5 s. `WantedBy` — starts at boot.

Start, then kill the hard way:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now shopnest-auth
sleep 10; systemctl status shopnest-auth --no-pager | head -9
OLD=$(systemctl show -p MainPID --value shopnest-auth); echo "PID before: $OLD"
sudo kill -9 $OLD; sleep 2; systemctl is-active shopnest-auth
sleep 8; systemctl is-active shopnest-auth; systemctl show -p MainPID --value shopnest-auth
```

`active` → `activating` after the kill → `active` with a **new PID** — it came back alone.

Note: auth generates a new signing key pair at every start, so tokens from before a restart stop working. Real systems keep their key.

### The second service

Copy with four changes: folder, env file, port, name.

```bash
sudo cp /etc/systemd/system/shopnest-auth.service /etc/systemd/system/shopnest-catalog.service
sudo sed -i 's#/opt/shopnest/auth#/opt/shopnest/catalog#g; s/auth\.env/catalog.env/; s/8001/8000/; s/user service/catalog service/' /etc/systemd/system/shopnest-catalog.service
sudo systemctl daemon-reload && sudo systemctl enable --now shopnest-catalog
sleep 10; for s in shopnest-auth shopnest-catalog; do printf "%-18s %s\n" $s "$(systemctl is-active $s)"; done
curl -s localhost:8000/health
free -m
```

Both `active`; health has `"status":"ok"` and `"database":"up"` — the chain reaches RDS. ~370 MB used of 1909.

## Part 9: nginx on port 80

```bash
sudo dnf install -y nginx
sudo systemctl enable --now nginx
```

nginx = reverse proxy: visitors talk to it on port 80, it talks to the services inside. One public door, one place for HTTPS later.

```bash
sudo tee /etc/nginx/conf.d/shopnest.conf > /dev/null <<'NGINX'
server {
    listen 80 default_server;
    listen [::]:80 default_server;

    location /api/v1/auth/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
    }

    location /api/v1/users {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
    }

    location /.well-known/ {
        proxy_pass http://127.0.0.1:8001;
        proxy_set_header Host $host;
    }

    location / {
        proxy_pass http://127.0.0.1:8002;
        proxy_set_header Host $host;
    }
}
NGINX
sudo nginx -t && sudo systemctl reload nginx
```

Auth/users/well-known paths → 8001. Everything else → catalog, **deliberately on wrong port 8002**. `nginx -t` checks syntax, not the port.

**See the mistake.** Laptop:

```bash
curl -s -w "\nHTTP %{http_code}\n" http://YOUR-PUBLIC-IP/health
```

**502 Bad Gateway** — nginx fine, the thing behind it did not answer. Server, read why:

```bash
sudo tail -n 3 /var/log/nginx/error.log | cut -c1-260
```

Last line (skip the `[notice]` reload lines): `connect() failed (111: Connection refused) ... upstream: "http://127.0.0.1:8002/health"` — the exact wrong port.

Fix and verify from the laptop:

```bash
sudo sed -i 's/8002/8000/' /etc/nginx/conf.d/shopnest.conf && sudo nginx -t && sudo systemctl reload nginx
curl -s http://YOUR-PUBLIC-IP/health
curl -s -o /dev/null -w "key list of the user service: HTTP %{http_code}\n" http://YOUR-PUBLIC-IP/.well-known/jwks.json
```

`"database":"up"`, HTTP 200. Whole shop through one door, nothing left on your laptop.

## Part 10: A disk, a snapshot, a restore

### Make the disk

EC2 → Volumes → **Create volume**. Two defaults are wrong: size **1** GiB (default 100), and Availability Zone = **your machine's zone** — a disk attaches only in its own zone, the most-missed detail. Tag `Name` = `shopnest-data`. Create, select, **Actions → Attach volume** → `/dev/sdf`.

Server — raw disk, format, mount, save a file:

```bash
lsblk
sudo mkfs -t xfs /dev/nvme1n1
sudo mkdir -p /data && sudo mount /dev/nvme1n1 /data && df -h /data
sudo chown ec2-user:ec2-user /data
echo "orders backup, 7 Nov: 42 orders" > /data/notes.txt
cat /data/notes.txt
```

AWS hands a raw disk like a USB stick: format, mount at `/data`. A mount is forgotten on restart — `/etc/fstab` remembers it (homework).

### Snapshot

EC2 → Snapshots → **Create snapshot** → volume `shopnest-data`. **Pending** ~90 s. At **Completed**, note the small size: a snapshot keeps only the blocks in use.

### Lose the file, get it back

```bash
rm /data/notes.txt && ls -l /data
```

Gone from the disk, still in the snapshot. Snapshot → **Actions → Create volume from snapshot** → zone = your machine's zone (console suggests another — fix it). Attach as `/dev/sdg`:

```bash
lsblk
sudo mkdir -p /restore && sudo mount -o nouuid /dev/nvme2n1 /restore
cat /restore/notes.txt
```

The file is back — now you *know* the snapshot works. A backup never restored is only a hope.

`nouuid`: the restored disk has the same file system id as the original; Linux refuses two disks with one id. Restored disks left attached are dangerous — after a restart the machine could mount the copy. Unmount, detach, delete when done. Trust the **volume id**, not the device name — names change.

## Part 11: An image of the machine

Instance → **Actions → Image and templates → Create image**. Name `shopnest-server-v1`, keep **Reboot instance** ticked, **remove the data volume** from the list (X on its row). **Create image**.

A machine from this image has Python, both services, nginx, unit files — ready in minutes. The reboot drops your SSH window; log back in after a minute. Build: ~9 min. It contains the env files with the password — keep it private. (RDS backs the DB up daily; a restore creates a *new* database with a *new* address — update the env file.)

After login:

```bash
uptime -p
for s in shopnest-auth shopnest-catalog; do printf "%-18s %s\n" $s "$(systemctl is-active $s)"; done
curl -s localhost:8000/health
```

`up 0 minutes`, both `active`, `"database":"up"` — restarted, you did nothing.

## Part 12: Running is not working

Break the catalog — a midnight password change:

```bash
sudo cp /etc/shopnest/catalog.env /root/catalog.env.good
sudo sed -i 's/shopnest_app:[0-9a-f]*@/shopnest_app:not-the-password@/' /etc/shopnest/catalog.env
sudo systemctl restart shopnest-catalog
sleep 10
```

Four commands:

```bash
systemctl status shopnest-catalog --no-pager | head -4
systemctl show -p NRestarts shopnest-catalog
curl -s -w '  HTTP %{http_code}\n' localhost:8000/health
sudo journalctl -u shopnest-catalog --no-pager -n 80 | sed 's/^.*\]: //' | grep -m1 "Access denied" | cut -c1-160
```

`active (running)`, `NRestarts=0` — and HTTP 500. **Running, but broken.** The trap: the program connects to the DB only on the first request that needs it. The health check tells the truth. The last command finds the decisive line:

```
asyncmy.errors.OperationalError: (1045, "Access denied for user 'shopnest_app'@'172.31.25.16' (using password: YES)")
```

`journalctl` prints everything the service prints. Using a coding assistant? Paste these outputs — it only knows what you paste. Fix:

```bash
sudo cp /root/catalog.env.good /etc/shopnest/catalog.env && sudo chmod 600 /etc/shopnest/catalog.env && sudo systemctl restart shopnest-catalog
sleep 10; curl -s localhost:8000/health
```

`"database":"up"` again.

## Part 13: Stop, start, and the changing address

Wait until the image is **Available** (EC2 → AMIs). **Instance state → Stop instance** — read the yellow warning, confirm. ~30 s to **Stopped**; **Public IPv4 goes empty**. Start it: **new** address. Laptop:

```bash
curl -s -m 6 -o /dev/null -w "old address: HTTP %{http_code} (000 means no answer)\n" http://OLD-PUBLIC-IP/health
curl -s -m 10 -o /dev/null -w "new address: HTTP %{http_code}\n" http://NEW-PUBLIC-IP/health
```

000 then 200 (services start by themselves). The address belongs to the machine only while it runs: **reboot** keeps it, **stop + start** does not — friends' bookmarks break. Fix: **Elastic IP**, billed by the hour (homework). Unchanged by stop + start: disk data, instance ID, key pair.

## Part 14: Clean-up — delete everything, in this order

Everything except the image, exactly in this order:

1. **Terminate the instance.** Before confirming, open *Release attached Elastic IPs* and *Delete EBS volumes* — they list what stays behind.
2. **Release the Elastic IP**, if made.
3. **Keep the AMI** `shopnest-server-v1` (~10¢/month). Later: Deregister + tick *Delete associated snapshots*.
4. **Delete the database.** RDS → Actions → Delete. **Untick** *Create final snapshot* and *Retain automated backups*. Confirm, type `delete me`.
5. **Delete the hand-made snapshot, data volume, restored volume.** Restored one: `sudo umount /restore` → Detach volume → wait *Available* → Delete volume (grey right after detaching — refresh). **Never** delete the snapshot described `Created by CreateImage` — the image needs it.
6. **Delete both security groups**, only after machine + DB fully gone. `shopnest-db-sg` **first** — its rule points at `shopnest-app-sg`.
7. **Delete the key pair** in AWS, plus `.pem` and the two `.tgz` files on the laptop.

**Final check.** EC2 Dashboard → Resources: 0 instances, 0 Elastic IPs, 0 key pairs, 0 volumes, 1 snapshot (image's), 1 security group (default). RDS: no databases.

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `UNPROTECTED PRIVATE KEY FILE! ... 0644 ... too open` | `chmod 400` the `.pem`. (Windows: WSL/Git Bash.) |
| `ssh` times out | Firewall rule ≠ your address. Edit SSH rule → Custom → curl's IPv4 + `/32`. Providers rotating between 2+ addresses: use Anywhere for this session only, delete the key same day. |
| `Permission denied (publickey,...)` | Wrong key file or user (user = `ec2-user`). |
| My IP button shows colons | IPv6; machine is IPv4. Custom + curl's IPv4 `/32`. |
| Lost DB password | Shown once. RDS → Modify → new master password → Apply immediately. |
| `read -rs` seems stuck | Normal — blank on purpose. Paste, Enter. |
| `ERROR 2003 ... Can't connect to MySQL server` | DB still Modifying, or group not attached. Wait for Available. |
| `ERROR 1045 ... Access denied for 'admin'` | Wrong password — often pasted extra space. Redo `read -rs`, type by hand. |
| `tar`/`scp`: `No such file or directory` | Wrong folder — run from the folder holding both projects. |
| `python3.14: command not found` | `sudo dnf install -y python3.14`; `No match for argument` → `sudo dnf makecache`, retry. |
| `ensurepip is not available` | `sudo dnf install -y python3.14-pip`, retry. |
| `Failed building wheel` | Wrong Python — 3.14 has wheels for every pinned package. |
| `ModuleNotFoundError: No module named 'app'` | Started outside project folder: `cd` first; unit file: check `WorkingDirectory=`. |
| `ValidationError ... Field required` at startup | Env file missing a variable — auth: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`; catalog: `SUPPLIER_BASE_URL`, `GROQ_API_KEY`, `DATABASE_URL`. Message names the field. |
| `status=203/EXEC` | Bad `ExecStart` path, usually venv. Check `ls -l /opt/shopnest/auth/.venv/bin/uvicorn`. |
| `Access denied for 'shopnest_app'` in log | Window closed before env files written; `APP_PWD` lost. New `APP_PWD=$(openssl rand -hex 16)`, `ALTER USER 'shopnest_app'@'%' IDENTIFIED BY '...'` as admin, rewrite both env files. |
| `active (running)` but every call 500 | DB problem. `curl localhost:8000/health`, read `journalctl` (Part 12). |
| Catalog 401 after auth restart | Auth made a new key pair; catalog caches old keys ~30 s. Wait, or restart catalog. |
| `502 Bad Gateway` | Port in config ≠ service port; error log shows `Connection refused` + upstream. |
| `curl localhost/api/v1/products` → 404 | Add `listen [::]:80 default_server;`, reload. |
| Volume missing on attach page | Wrong zone — delete, recreate in machine's zone. |
| `mount: ... bad superblock` on restored volume | Same fs id as original: `sudo mount -o nouuid`. |
| `shopnest-db-sg` won't delete | Rule points at `shopnest-app-sg`. Delete it first; wait until machine + DB gone. |
| `[Errno 98] address already in use` | Hand-started service holds the port: `pkill -f "uvicorn app.main"`, restart unit. |
| Create-database opens on Aurora | New-account default — click **MySQL** first. |

## Homework

**Must 1 — clean up and check.** Delete everything except the image. Screenshot EC2 Dashboard zeros (1 snapshot: the image's) + RDS with no databases.

**Must 2 — group vs address.** Write 5 lines: the DB rule uses `shopnest-app-sg`. What happens to a rule with an *address* when the server is replaced? When its address changes? Use Part 13's stop + start.

**Optional — before the clean-up:**

1. **Shop through port 80.** Sign up (201) → customer creates product → 403 → role change → new login → admin creates → 201. Laptop / server / laptop:
   ```bash
   # Laptop:
   BODY='{"title":"Lunch Box","price":"199.00","stock":3,"category":"kitchen-accessories"}'
   curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/signup -H 'Content-Type: application/json' -d '{"email":"admin@shopnest.com","password":"Password123"}'
   TOKEN=$(curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/login -d 'username=admin@shopnest.com&password=Password123' | jq -r .access_token)
   curl -s -o /dev/null -w "customer: %{http_code}\n" -X POST http://YOUR-PUBLIC-IP/api/v1/products -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "$BODY"
   # Server (new window: export ENDPOINT=YOUR-ENDPOINT first; waits for ADMIN password):
   read -rs MYSQL_PWD; export MYSQL_PWD
   mysql -h $ENDPOINT -u admin -e "UPDATE shopnest_auth.users SET role='ADMIN' WHERE email='admin@shopnest.com'"
   # Laptop:
   TOKEN=$(curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/login -d 'username=admin@shopnest.com&password=Password123' | jq -r .access_token)
   curl -s -o /dev/null -w "admin: %{http_code}\n" -X POST http://YOUR-PUBLIC-IP/api/v1/products -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "$BODY"
   ```
2. **Two locks on port 8000.** Laptop: `http://YOUR-PUBLIC-IP:8000/health` must give 000. Server: `sudo ss -ltnp | awk '/:(8000|8001) /{print $4}'`. Why is neither open to the world?
3. **Mount that survives reboot.** `/etc/fstab` with the disk's UUID (`sudo blkid -s UUID -o value /dev/nvme1n1`), options `defaults,nofail`, test `sudo umount /data && sudo mount -a`. Why UUID, not device name? (Disks swap names after stop + start; a restored copy shares the UUID.)
4. **RDS backups.** Maintenance & backups → backup retention. Actions → read *Restore to point in time*, *Create read replica*.
5. **Elastic IP.** Allocate → associate → curl → stop + start → curl again — address survives. Release when done.
6. **Credit specification.** Launch instance (don't launch) → Advanced details → Credit specification = Unlimited. 3 lines: Unlimited vs Standard, which is safer for a class machine? (t3 earns credits idle, spends them under load. Unlimited keeps going at extra cost; Standard slows down, same bill.)
7. **Was t3.small enough?** From image `shopnest-server-v1`, launch t3.micro in `shopnest-app-sg`, same key. Wait 2 min, `free -m`, `curl localhost:8000/health`. Both services up? `"database":"up"`? 3 lines: what for a real shop, why. Terminate when done. (Image holds env files — finds the DB while it exists.)

## Six things to remember

1. Open the database to a **group**, not an address.
2. A program in a terminal is **not a service** — systemd starts it at boot, restarts it after a crash.
3. Secrets live in a **mode 600** file, never typed on the command line.
4. A backup you **never restored** is only a hope.
5. **Running ≠ working.** Health check first, then `journalctl`.
6. Stop + start **changes the public address**; delete everything **in order**.
