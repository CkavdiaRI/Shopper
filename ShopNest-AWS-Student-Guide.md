# ShopNest on AWS: Deploy Both Services by Hand

A step-by-step guide for students. In an earlier class, Elastic Beanstalk did six jobs for you without ever logging in to a machine. In this guide you do the same jobs by hand on a small server in AWS, so the manager is no longer a mystery.

By the end you will have both ShopNest services (the user service on port 8001 and the catalog service on port 8000) running on an EC2 server, with an nginx reverse proxy in front and an RDS MySQL database behind, plus a disk, a snapshot you have actually restored, and an image of the whole machine. 

## What you need before you start

- Your two project folders (`user-auth-service` and `product-catalog-service`; in some copies the second folder is spelled `product-catalogue-service` — keep using whatever name you have).
- Each folder must contain `app`, `migrations`, `alembic.ini` and `requirements.txt`. Check with:
  ```bash
  ls user-auth-service product-catalog-service
  ```
- MySQL installed on your laptop, plus `curl`, `jq`, `ssh`, `scp` and `tar`.
- An AWS account on the Free plan.
- On Windows: use WSL or Git Bash for every command in this guide.

**Cost warning.** The server costs about two cents an hour and the database costs about as much. Together they are about 29 dollars a month if you leave them on. Do every step in one sitting if you can, and always finish with the clean-up section. Never end a session without deleting things.

## Words you will meet

- **EC2** — a computer you rent from AWS by the hour.
- **EBS (Elastic Block Store)** — a disk for an EC2 machine. It is not memory and has nothing to do with Elastic Beanstalk.
- **RDS** — a database that AWS runs for you. You get an address (an *endpoint*) and a user.
- **Security group** — a firewall rule list. It says which address or which group may reach which port.
- **Snapshot** — a photo of a disk, kept by AWS. **AMI** — a snapshot of the root disk plus a label, so you can start more machines just like this one.
- **venv** — a private box of Python packages for one app.
- **systemd** — the part of Linux that starts programs at boot and restarts them when they crash.
- **nginx** — a web server. Here it sits on port 80 and passes each request to the right service. This is called a *reverse proxy*.

## The big picture

Your laptop talks to the server through two doors: port 22 to log in and port 80 for the web. On the server, nginx takes each request and hands it to the user service or the catalog service. Both services talk to the database, which sits in its own box with a door that opens for the server only.

---

## Part 1: Create the database (do this first)

The database takes 10–15 minutes to become ready, so create it before anything else.

1. In the AWS console open **RDS**, then **Create database**.
2. On a new account the page opens with **Aurora (PostgreSQL)** and **Express configuration** already chosen. Click **MySQL** first — the choices change and Easy create with Free tier appears.
3. Choose **Easy create**, size **Free tier**, name `shopnest-db`, user `admin`.
4. Choose **Self managed** and **Auto generate password**. AWS shows the password **only once** — copy it into your own private note now. If you lose it, you must set a new one later via Modify.
5. Leave every other setting as it is, and click **Create database**.

Note three defaults on the last screen, because they matter later: **Public access is No**, the firewall is the group called **default**, and **automatic backups are on**.

The status goes through *Creating*, *Configuring*, *Backing-up* and *Modifying*, and only then **Available**. Come back when it says Available. You can create the server (Part 2) while you wait.

## Part 2: Create the server

1. Search for **EC2**, click **Launch instance**.
2. In **Name**, type `shopnest-server`. Keep **Amazon Linux 2023** (the login user is `ec2-user`).
3. In **Instance type**, choose **t3.small** (2 CPU cores, 2 GiB memory, about two cents an hour).
4. Under **Key pair**, click **Create new key pair**. Name: `shopnest-key`. Keep RSA and `.pem`. Click **Create key pair** — the browser downloads `shopnest-key.pem`. Move it into a folder in your home directory:
   ```bash
   mkdir -p ~/aws
   # move the downloaded shopnest-key.pem into ~/aws
   ```
   AWS keeps no copy. If you lose this file, nobody can open the machine — there is no SSH password at all.
5. Scroll to **Network settings**, click **Edit**:
   - Set the group name to `shopnest-app-sg`.
   - The default SSH rule allows *Anywhere* (0.0.0.0/0). Change it: **Source type: Custom**, and type your own public IPv4 address with `/32` at the end, e.g. `203.0.113.25/32`. Find your address with:
     ```bash
     curl -s https://checkip.amazonaws.com
     ```
   - Do **not** use the **My IP** button — on many networks it fills in a long IPv6 address with colons, and this machine only has IPv4, so the rule would never match and you would be locked out.
   - Click **Add security group rule**, type **HTTP**, source **Anywhere**. Port 80 is open to everyone because the whole world should see your shop.
6. Click **Launch instance**. Open **Instances** and wait for **Running**.
7. Note two things: the **public IPv4 address** and the **Availability Zone** (for example `us-east-1c`). You need the zone later when you create a disk.

## Part 3: Log in and look around

On your laptop:

```bash
chmod 400 ~/aws/shopnest-key.pem
ssh -i ~/aws/shopnest-key.pem ec2-user@YOUR-PUBLIC-IP
```

SSH refuses a key file that other people can read, so make it private first. The first time, SSH asks if you trust the server — type `yes`.

You should see a prompt like `[ec2-user@ip-172-31-25-16 ~]$`. Look around:

```bash
cat /etc/os-release | head -3
free -m
python3 --version
python3.14 --version
```

Expect Amazon Linux 2023, about 1900 MB of memory, Python 3.9, and `command not found` for Python 3.14. There is a Python on the machine but it is old and belongs to the system — leave it alone. You will install 3.14 next to it.

## Part 4: Open the door of the database

The database currently accepts nobody. You will open it not to an address but to a *group* — this is the most important idea in the whole guide.

1. In RDS, open **Databases**, click `shopnest-db`, and copy the **Endpoint** (a long name ending in `.rds.amazonaws.com`) into your note.
2. In EC2, open **Security groups**, then **Create security group**. Name: `shopnest-db-sg`. Under inbound rules, click **Add rule**: type **MYSQL/Aurora** (port 3306 fills in by itself). In the **Source** box, type `shopnest-app` and pick `shopnest-app-sg` from the list. Click **Create security group**.

   Look at the source: it is not an address, it is the name of a group. Think of a badge, not a home address. When a new machine gets the badge it is let in, and nobody has to change the list.
3. Back in RDS, select `shopnest-db`, click **Modify**, scroll to Connectivity → Security group, remove **default** and add `shopnest-db-sg`. Click **Continue**, choose **Apply immediately**, and confirm. Wait for **Successfully modified**.

**Check that the door is really closed for your laptop.** On your laptop (any password will do — the connection never gets that far):

```bash
mysql --connect-timeout=8 -h YOUR-ENDPOINT -u admin -pwrong -e 'select 1'
```

After about 8 seconds you should see `ERROR 2003 (HY000): Can't connect to MySQL server on 'YOUR-ENDPOINT:3306' (60)`. It does not even say wrong password: the door is closed, so with no address there is no answer. If you have no `mysql` on the laptop, a visual tool such as Workbench will time out the same way.

**Now connect from the server**, which wears the badge:

```bash
sudo dnf install -y mariadb1011-client-utils
export ENDPOINT=YOUR-ENDPOINT
read -rs MYSQL_PWD; export MYSQL_PWD
```

`read -rs` stays blank on purpose — paste the ADMIN password and press Enter.

## Part 5: Make the schemas and a small user

Still on the server, in the same window:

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

You should see `8.4.11` and `admin@%`, then a list of databases containing `shopnest_auth` and `shopnest_catalog` alongside the ones AWS makes (`information_schema`, `mysql`, `performance_schema`, `sys`).

Why not use `admin` for the services? Because a hacked app would then give the attacker all the power of admin. `shopnest_app` is a small user for two schemas only. Its password was generated by the machine, so nobody typed it and nobody saw it — and **do not close this window yet** (see the troubleshooting list for why).

## Part 6: Python, the code, and the packages

On the **server**, install Python 3.14 next to the system Python and make a folder for the code:

```bash
sudo dnf install -y python3.14
python3.14 --version
sudo mkdir -p /opt/shopnest && sudo chown ec2-user:ec2-user /opt/shopnest
```

On your **laptop**, in the folder that holds both project folders, make one small archive per service and send both:

```bash
(cd user-auth-service && COPYFILE_DISABLE=1 tar czf ../auth.tgz --exclude=__pycache__ app migrations alembic.ini requirements.txt)
(cd product-catalog-service && COPYFILE_DISABLE=1 tar czf ../catalog.tgz --exclude=__pycache__ app migrations alembic.ini requirements.txt)
scp -i ~/aws/shopnest-key.pem auth.tgz catalog.tgz ec2-user@YOUR-PUBLIC-IP:/opt/shopnest/
```

Each archive is only about 10 KB: just code, migrations and the package list. **Never** put `.env` (it carries secrets) or `.venv` (huge, and it would not even work on another machine) in the archive. `COPYFILE_DISABLE` is only for the Mac, so it does not add hidden files.

On the **server**, unpack and create a venv for each service. This starts the catalog install in the background and runs the auth install in front of you (takes about 30 seconds on a t3.small):

```bash
cd /opt/shopnest && mkdir auth catalog && tar xzf auth.tgz -C auth && tar xzf catalog.tgz -C catalog
(cd /opt/shopnest/catalog && python3.14 -m venv .venv && .venv/bin/pip install -q -r requirements.txt > /tmp/catalog-pip.log 2>&1 &)
cd /opt/shopnest/auth && python3.14 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
```

Every service gets its own venv because the two services need different versions of some packages. Use Python 3.14 — it is the version with a ready-made Linux wheel for every pinned package, so pip needs no compiler.

## Part 7: Secrets in a locked file, and the tables

The secrets go into files that only root can read. These environment files replace the settings page of Beanstalk. The password goes from the shell variable straight into the locked file and never appears on the screen.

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

You should see `-rw-------` for both files, and then `Permission denied` when you try to `cat` the env file. Mode 600 means only the owner can read and write — even `ec2-user` cannot. Since the password was never typed, the shell history has nothing to find. The Google values are harmless placeholder texts.

Now make the tables. The app does not make them by itself; Alembic does, using the same settings the service will use. Each run happens inside its own brackets so the secrets do not stay in the window. Then forget the variable:

```bash
for s in auth catalog; do (cd /opt/shopnest/$s && set -a && source <(sudo cat /etc/shopnest/$s.env) && set +a && .venv/bin/alembic upgrade head); done
unset APP_PWD
```

Expect lines saying `Running upgrade ... create users` for the user service and four `Running upgrade` lines for the catalog. This is the same command you ran at home — it just now runs against the database in AWS.

## Part 8: A program in a terminal is not a service

First run the user service the way you run it at home. Open two SSH windows. In window 1:

```bash
cd /opt/shopnest/auth && set -a && source <(sudo cat /etc/shopnest/auth.env) && set +a && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8001
```

You will see `INFO` lines ending with `Uvicorn running on http://127.0.0.1:8001`, and the window stays busy.

In window 2:

```bash
curl -s -o /dev/null -w 'HTTP %{http_code}\n' localhost:8001/.well-known/jwks.json
```

You get `HTTP 200`. Now **close window 1 entirely** (do not press Ctrl+C — closing the whole window is the point) and run the curl again in window 2:

```bash
curl -s -o /dev/null -w 'HTTP %{http_code}\n' localhost:8001/.well-known/jwks.json
ss -ltn | grep 8001 || echo "nothing is listening on 8001"
```

`HTTP 000`, and nothing is listening. A program started in a terminal belongs to that terminal: it dies when the window closes, when it crashes, or when the machine reboots. That is not a service. You need something that *owns* the program — that is **systemd**.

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

What each line means:

- `User` — who runs the program. `WorkingDirectory` — where to start it (a missing or wrong one causes `ModuleNotFoundError: No module named 'app'`).
- `EnvironmentFile` — the locked file with the secrets.
- `ExecStart` — the exact command, the same line the Procfile had. `--host 127.0.0.1` makes it listen on this machine only; the only public door will be nginx.
- `Restart=on-failure` — if the program dies, systemd waits five seconds and starts it again.
- `WantedBy=multi-user.target` — why it starts at every boot.

Start it, look at it, and then kill it the hard way:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now shopnest-auth
sleep 10; systemctl status shopnest-auth --no-pager | head -9
OLD=$(systemctl show -p MainPID --value shopnest-auth); echo "PID before: $OLD"
sudo kill -9 $OLD; sleep 2; systemctl is-active shopnest-auth
sleep 8; systemctl is-active shopnest-auth; systemctl show -p MainPID --value shopnest-auth
```

You will see `active (running)`, then `activating` two seconds after the kill, and then `active` again with a **new process number** — it came back by itself and nobody pressed anything.

One thing to remember: the user service makes a new signing key pair at every start, so tokens issued before a restart stop working. A real system would keep its key.

### The second service

The catalog unit is a copy with four changes: folder, env file, port, name.

```bash
sudo cp /etc/systemd/system/shopnest-auth.service /etc/systemd/system/shopnest-catalog.service
sudo sed -i 's#/opt/shopnest/auth#/opt/shopnest/catalog#g; s/auth\.env/catalog.env/; s/8001/8000/; s/user service/catalog service/' /etc/systemd/system/shopnest-catalog.service
sudo systemctl daemon-reload && sudo systemctl enable --now shopnest-catalog
sleep 10; for s in shopnest-auth shopnest-catalog; do printf "%-18s %s\n" $s "$(systemctl is-active $s)"; done
curl -s localhost:8000/health
free -m
```

Both services should say `active`, and the health answer should contain `"status":"ok"` and `"database":"up"` — the catalog really asked the database in AWS and got an answer, so the whole chain works. `free -m` should show roughly 370 MB used out of 1909.

## Part 9: nginx on port 80

The world still cannot see the services. Install nginx:

```bash
sudo dnf install -y nginx
sudo systemctl enable --now nginx
```

nginx is a reverse proxy: people talk to nginx on port 80, and nginx talks to the services on the inside. One public door, and one place to add HTTPS later — like a reception desk where visitors only talk to reception, and reception sends each visitor to the right room.

Create the proxy config:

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

Paths starting with `api/v1/auth` or `api/v1/users` go to the user service on 8001, and so does the well-known path with the key list. Everything else goes to the catalog — **on purpose at the wrong port 8002**, so you can see what a mistake looks like. `nginx -t` says `syntax is ok`: it checks the file, not whether the port is right.

**Deliberately break it and read the reason.** From your laptop:

```bash
curl -s -w "\nHTTP %{http_code}\n" http://YOUR-PUBLIC-IP/health
```

You get an HTML page with **502 Bad Gateway**. A 502 is not about your code — it only means nginx is fine and the thing behind it did not answer. On the server, read why:

```bash
sudo tail -n 3 /var/log/nginx/error.log | cut -c1-260
```

Skip the two `[notice]` lines from the reload. The last line says `connect() failed (111: Connection refused) while connecting to upstream, ... upstream: "http://127.0.0.1:8002/health"`. The log tells you the exact wrong port.

Fix it and check both services from the laptop:

```bash
sudo sed -i 's/8002/8000/' /etc/nginx/conf.d/shopnest.conf && sudo nginx -t && sudo systemctl reload nginx
curl -s http://YOUR-PUBLIC-IP/health
curl -s -o /dev/null -w "key list of the user service: HTTP %{http_code}\n" http://YOUR-PUBLIC-IP/.well-known/jwks.json
```

Expect `"database":"up"` and HTTP 200. The whole shop now runs on one small machine with its database in its own box, everything through one door on port 80 — and nothing of it is on your laptop any more.

## Part 10: A second disk, a snapshot, and a restore

Three things look alike here. A **volume** is a disk. A **snapshot** is a photo of a disk that AWS keeps for you. An **AMI** is a photo of the root disk with a label, so you can build the same machine again.

### Make the disk

In EC2, open **Volumes**, click **Create volume**. Two values on this screen are wrong for you by default:

- Size: set **1** GiB (the default says 100).
- Availability Zone: set it to **the zone of your machine** (ours was `us-east-1c`). A disk can only be attached to a machine in its own zone — this is the most commonly missed detail on the screen.

Add a tag: key `Name`, value `shopnest-data`. Create it, select it, **Actions → Attach volume**, choose the machine and device name `/dev/sdf`.

On the server, look at the raw disk, format it, mount it, and save a file on it:

```bash
lsblk
sudo mkfs -t xfs /dev/nvme1n1
sudo mkdir -p /data && sudo mount /dev/nvme1n1 /data && df -h /data
sudo chown ec2-user:ec2-user /data
echo "orders backup, 7 Nov: 42 orders" > /data/notes.txt
cat /data/notes.txt
```

AWS gives a raw disk like a new USB stick: format it with a file system, mount it into `/data`. The name `nvme1n1` appears because AWS shows an EBS volume as a fast disk of that kind. Note that a mount is forgotten on restart — a file called `/etc/fstab` is what remembers it (see homework).

### Snapshot it

In EC2, open **Snapshots**, click **Create snapshot**, choose the volume `shopnest-data`, and create it. It is **Pending** for about 90 seconds. When it says **Completed**, look how small it is: a snapshot keeps only the blocks of the disk that are in use, so it does not cost as much as the whole disk.

### Lose the file and get it back

```bash
rm /data/notes.txt && ls -l /data
```

The file is gone from the disk — but it is still inside the snapshot.

Select the snapshot, **Actions → Create volume from snapshot**, set the zone to the zone of your machine (the console again suggests a different zone — fix it). Create the volume, attach it as `/dev/sdg`. Then on the server:

```bash
lsblk
sudo mkdir -p /restore && sudo mount -o nouuid /dev/nvme2n1 /restore
cat /restore/notes.txt
```

The file is back. Now you *know* the snapshot works — a backup you never restored is only a hope.

The `nouuid` option: a snapshot is a full copy, so the new disk has the same file system id as the original, and Linux refuses two disks with the same id at once. The option says to ignore the id for this mount. Also remember: a restored disk left attached is a danger, because after a restart the machine could mount the copy instead of the real disk. A restore test is only a test — when done, unmount, detach and delete it (in the clean-up list). And when looking at disks, check the **volume id**, not the device name: names can change.

## Part 11: An image of the whole machine

Select the instance. **Actions → Image and templates → Create image**. Name: `shopnest-server-v1`. Leave **Reboot instance** ticked. In the list of volumes, **remove the data volume** with the X at the end of its row (data belongs to the data, not to the machine image). Click **Create image**.

A new machine from this image already has Python, both services, nginx and the unit files — ready in minutes. The machine reboots now so the disk is clean for the snapshot; your SSH window will drop, log in again after a minute. The image takes about nine minutes to build. It contains the env files with the password, so keep it private.

After logging back in, check that everything came back by itself:

```bash
uptime -p
for s in shopnest-auth shopnest-catalog; do printf "%-18s %s\n" $s "$(systemctl is-active $s)"; done
curl -s localhost:8000/health
```

`up 0 minutes`, both services `active`, health `"database":"up"` — the machine restarted and you did nothing.

One more word about database backups: RDS takes one every day by itself. A restore makes a *new* database with a *new* address, so you would change the address in your env file.

## Part 12: Running is not the same as working

Imagine that in the middle of the night somebody changes a password and the catalog stops working. Break it on purpose:

```bash
sudo cp /etc/shopnest/catalog.env /root/catalog.env.good
sudo sed -i 's/shopnest_app:[0-9a-f]*@/shopnest_app:not-the-password@/' /etc/shopnest/catalog.env
sudo systemctl restart shopnest-catalog
sleep 10
```

Now look at the service with four commands:

```bash
systemctl status shopnest-catalog --no-pager | head -4
systemctl show -p NRestarts shopnest-catalog
curl -s -w '  HTTP %{http_code}\n' localhost:8000/health
sudo journalctl -u shopnest-catalog --no-pager -n 80 | sed 's/^.*\]: //' | grep -m1 "Access denied" | cut -c1-160
```

You will see `Active: active (running)`, `NRestarts=0` — and `Internal Server Error` HTTP 500. **The status says running and the shop is broken.** That is the trap: the program connects to the database only when the first request needs it, so the health check is the one that tells the truth. An app that started is not an app that works.

The last command finds the decisive line:

```
asyncmy.errors.OperationalError: (1045, "Access denied for user 'shopnest_app'@'172.31.25.16' (using password: YES)")
```

`journalctl` shows everything the service prints. If you use a coding assistant, paste these outputs into it and ask for the cause — the assistant only knows what you paste, so the commands that produce the right paste are the skill.

Fix it:

```bash
sudo cp /root/catalog.env.good /etc/shopnest/catalog.env && sudo chmod 600 /etc/shopnest/catalog.env && sudo systemctl restart shopnest-catalog
sleep 10; curl -s localhost:8000/health
```

Health says `"database":"up"` again.

## Part 13: Stop, start, and the changing address

When the image says **Available** in EC2 → **AMIs**, stop the machine: select it, **Instance state → Stop instance**. Read the yellow warning about Elastic IPs and EBS volumes, and confirm. In about 30 seconds the state is **Stopped** and the **Public IPv4 address is empty**. Start it again — you get a **new** address. From your laptop:

```bash
curl -s -m 6 -o /dev/null -w "old address: HTTP %{http_code} (000 means no answer)\n" http://OLD-PUBLIC-IP/health
curl -s -m 10 -o /dev/null -w "new address: HTTP %{http_code}\n" http://NEW-PUBLIC-IP/health
```

Expect 000 for the old address and 200 for the new (the services start by themselves). The public address belongs to the machine only while it runs: stop it and the address goes; start it and you get a new one. A **reboot** keeps the address, but a **stop and start** does not — so a stop and start would break the bookmarks of your friends. The fix is an **Elastic IP**, an address that is yours until you give it back, and it costs money by the hour (homework).

Note what stays the same after a stop and start: the data on the disk, the instance ID, the key pair.

## Part 14: Clean-up — delete everything, in this order

If you leave everything on, the machine and database cost about four cents an hour — about 29 dollars a month before the disks. Delete everything **except the image**, in exactly this order:

1. **Terminate the instance.** Instance state → Terminate (delete) instance. Before confirming, open the sections *Release attached Elastic IPs* and *Delete EBS volumes* — they show what will stay behind.
2. **Release the Elastic IP**, if you made one.
3. **Keep the AMI** `shopnest-server-v1` (it costs about 10 cents a month). When you no longer need it: Deregister it and tick *Delete associated snapshots*.
4. **Delete the database.** In RDS: Actions → Delete. **Untick** *Create final snapshot* and **untick** *Retain automated backups*. Tick the confirmation box and type `delete me`.
5. **Delete the hand-made snapshot, the data volume, and the restored volume.** For the restored one, in this order: on the server `sudo umount /restore`, then Actions → Detach volume, wait until the state is *Available*, then Actions → Delete volume (the delete item is grey right after detaching — refresh the list first). **Do not** delete the snapshot whose description starts with `Created by CreateImage` — it belongs to the image.
6. **Delete the two security groups**, only after the machine and the database are fully gone. Delete `shopnest-db-sg` **first**, because its rule points at `shopnest-app-sg`.
7. **Delete the key pair** in AWS, plus the `.pem` file and the two `.tgz` files on your laptop.

**Final check.** The EC2 Dashboard → Resources box must show 0 for Instances (running), Elastic IPs, Key pairs and Volumes; 1 snapshot (the image's); 1 security group (the default one). In RDS: no databases.

---

## Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| `WARNING: UNPROTECTED PRIVATE KEY FILE! ... Permissions 0644 ... are too open` | Run `chmod 400` on the `.pem` file. SSH refuses a key that other people can read. (On Windows, use WSL or Git Bash.) |
| `ssh` waits and then times out | The firewall rule does not match your address. Run `curl -s https://checkip.amazonaws.com`, edit the SSH rule, choose Custom, type the address with `/32`. Some internet providers send one home's traffic through two or more public addresses, so a `/32` rule works only part of the time — then choose Anywhere for this session only and delete the key the same day. |
| `Permission denied (publickey,...)` | Wrong key file, or wrong user. The user is `ec2-user`. |
| My IP button shows an address with colons | That is IPv6; the machine has IPv4 only. Use Custom with the IPv4 address from curl, with `/32`. |
| Lost the database password | It was shown only once. Choose Modify on the database and set a new master password, choose Apply immediately. |
| `read -rs` shows nothing and seems stuck | Normal. The screen stays blank on purpose. Paste the password and press Enter. |
| `ERROR 2003 ... Can't connect to MySQL server` | The database is still Modifying, or the new security group is not on it yet. Wait for Available; check the Security box on the database page. |
| `ERROR 1045 ... Access denied for user 'admin'` | The password in the shell is not the database password — often a pasted extra space. Run `read -rs MYSQL_PWD; export MYSQL_PWD` again and type it by hand. |
| `tar` or `scp` says `No such file or directory` | You are in the wrong folder. Run the tar lines from the folder that holds both project folders. |
| `python3.14: command not found` | Run `sudo dnf install -y python3.14`. If `dnf` says `No match for argument`, run `sudo dnf makecache` and retry. |
| `ensurepip is not available` | Run `sudo dnf install -y python3.14-pip` and retry. |
| `Failed building wheel` during pip install | Wrong Python version. Use Python 3.14, the one with ready-made Linux wheels for every package. |
| `ModuleNotFoundError: No module named 'app'` | The service did not start in the project folder. By hand, run `cd /opt/shopnest/auth` first. In a unit file, check `WorkingDirectory=`. |
| `ValidationError ... Field required` at startup | A variable is missing in the env file. The user service needs `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SESSION_SECRET`; the catalog needs `SUPPLIER_BASE_URL`, `GROQ_API_KEY`, `DATABASE_URL`. The message names the field. |
| `status=203/EXEC` in `systemctl status` | systemd cannot start the file in `ExecStart` — usually a wrong venv path. Check with `ls -l /opt/shopnest/auth/.venv/bin/uvicorn`. |
| `Access denied for user 'shopnest_app'` in the log | The env file lost the generated password — usually because the window was closed before the env files were written, so `APP_PWD` is gone. Make a new one with `APP_PWD=$(openssl rand -hex 16)`, run `ALTER USER 'shopnest_app'@'%' IDENTIFIED BY '...'` as admin, and write both env files again. |
| Service `active (running)` but every call gives 500 | The service started but the database is the problem. Run `curl localhost:8000/health` and read `journalctl` (see Part 12). |
| Catalog answers 401 for a new token right after the user service restarted | The user service makes a new key pair at every start and the catalog holds the old key list for a while. Wait 30 seconds or restart the catalog. Real systems keep their keys. |
| `502 Bad Gateway` | nginx cannot reach the service. Compare the port in the config with the service's port; the error log says `Connection refused` and the upstream address. |
| `curl localhost/api/v1/products` gives 404 from nginx | Add `listen [::]:80 default_server;` to the config and reload. |
| New volume does not appear on the attach page | It is in another zone. Delete it and create it in the zone of the machine. |
| `mount: ... wrong fs type, bad option, bad superblock` on a restored volume | The file system id is the same as the original. Use `sudo mount -o nouuid`. Check with `sudo dmesg \| tail -n 3`. |
| `shopnest-db-sg` cannot be deleted | Its rule points at `shopnest-app-sg`. Delete the database group first, and wait until the machine and database are fully gone. |
| `[Errno 98] address already in use` or the unit stays `activating` | A hand-started service still holds the port. Find it with `ss -ltnp \| grep 8001`, stop it with `pkill -f "uvicorn app.main"`, and start the unit again. |
| The create-database page opens on Aurora PostgreSQL | That is the default on a new account. Click **MySQL** first. |

## Homework

**Must 1 — clean up and check.** Delete everything from today except the image, and screenshot the EC2 Dashboard with zeros (one snapshot allowed: the image's) and the RDS list with no databases. Steps are in the clean-up section.

**Must 2 — why a group and not an address?** Write 5 lines. The database rule uses `shopnest-app-sg`. What happens to a rule with an *address* in it when the server is replaced? When the server's address changes? Use the stop and start from Part 13.

**Optional (do before the clean-up, while the machine still runs):**

1. **The shop through port 80.** Sign up, make the person an admin, create a product. Sign-up gives 201; a customer cannot create a product (403); after the role change and a new login, the admin can (201). Run the first block on the laptop, the second on the server (it waits for the ADMIN password — re-set `export ENDPOINT=YOUR-ENDPOINT` in a new server window first), the third on the laptop:
   ```bash
   # Laptop:
   BODY='{"title":"Lunch Box","price":"199.00","stock":3,"category":"kitchen-accessories"}'
   curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/signup -H 'Content-Type: application/json' -d '{"email":"admin@shopnest.com","password":"Password123"}'
   TOKEN=$(curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/login -d 'username=admin@shopnest.com&password=Password123' | jq -r .access_token)
   curl -s -o /dev/null -w "customer: %{http_code}\n" -X POST http://YOUR-PUBLIC-IP/api/v1/products -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "$BODY"

   # Server:
   read -rs MYSQL_PWD; export MYSQL_PWD
   mysql -h $ENDPOINT -u admin -e "UPDATE shopnest_auth.users SET role='ADMIN' WHERE email='admin@shopnest.com'"

   # Laptop:
   TOKEN=$(curl -s -X POST http://YOUR-PUBLIC-IP/api/v1/auth/login -d 'username=admin@shopnest.com&password=Password123' | jq -r .access_token)
   curl -s -o /dev/null -w "admin: %{http_code}\n" -X POST http://YOUR-PUBLIC-IP/api/v1/products -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d "$BODY"
   ```
2. **The two locks on port 8000.** From the laptop, call `http://YOUR-PUBLIC-IP:8000/health` (it must give 000). On the server, run `sudo ss -ltnp | awk '/:(8000|8001) /{print $4}'`. Why do both answers say the services are not open to the world?
3. **A mount that survives a reboot.** Put the data disk in `/etc/fstab` using its UUID (`sudo blkid -s UUID -o value /dev/nvme1n1`) with options `defaults,nofail`, then test with `sudo umount /data && sudo mount -a`. Why the UUID and not the device name? (After a stop and start the two disks swap their names, and a restored copy has the same UUID as the real disk.)
4. **The RDS backups.** In RDS open Maintenance & backups and find the retention of the automatic backups. Open Actions and read the names *Restore to point in time* and *Create read replica*.
5. **An Elastic IP.** Allocate one, associate it with the machine, call it with curl, stop and start the machine, call it again — the address now survives. Release it when done.
6. **Read the advanced launch settings.** Open Launch instance without launching, open Advanced details, find the **Credit specification** (it says Unlimited). Write 3 lines on the difference between Unlimited and Standard, and which is safer for a class machine. (A t3 machine earns credits when idle and spends them when it works hard. Unlimited keeps going when the credits run out and you pay extra; Standard slows down and the bill stays the same.)
7. **Was the small machine enough?** From the image `shopnest-server-v1`, launch a t3.micro in `shopnest-app-sg` with the same key, wait two minutes, log in, run `free -m` and `curl localhost:8000/health`. Do both services run, and does health say `"database":"up"`? Write 3 lines on what you would choose for a real shop, and why. Terminate this machine when done. (The image holds the env files, so the new machine finds the database by itself as long as the database still exists.)

## Six things to remember

1. Open the database to a **group**, not to an address.
2. A program in a terminal is **not a service**. systemd restarts it and starts it at boot.
3. Secrets go in a file with **mode 600**, and nobody ever types them on the command line.
4. A backup you **never restored** is only a hope.
5. **Running does not mean working.** Ask the health check first, then read `journalctl`.
6. Stop and start **changes the public address**, and you delete everything **in order**.
