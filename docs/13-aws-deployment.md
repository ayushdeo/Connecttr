# 13. Deploying on AWS

Two ways to run Connecttr on AWS. Start with **one Lightsail box**; move to **Fargate**
when one box is no longer enough. Both use the same Docker images and the same
MongoDB, so the move is a redeploy, not a rewrite. Nothing has been created on AWS yet:
this page is the runbook for both.

| | Lightsail (start here) | Fargate (scale path) |
|---|---|---|
| What runs where | Caddy + API + outreach engine on one VM, MongoDB on Atlas | API and engine as ECS services behind a load balancer, frontend on S3 + CloudFront |
| Cost | about $12 a month (2 GB bundle); Atlas M0 free | about $50 a month before traffic |
| Setup | `terraform apply`, point a domain at the IP, copy `.env`, run a workflow | `terraform apply`, set repository variables, run a workflow |
| HTTPS | Caddy gets Let's Encrypt certificates itself | CloudFront default certificate (custom domain is a later step) |
| Limits | one machine: a restart means a minute of downtime; no autoscaling | none that matter at this stage |
| Code | [`infra/lightsail/`](../infra/lightsail), [`deploy/`](../deploy), [`deploy-lightsail.yml`](../.github/workflows/deploy-lightsail.yml) | [`infra/aws/`](../infra/aws), [`deploy.yml`](../.github/workflows/deploy.yml) |

Email does not go through AWS in either case. Users connect their own Gmail or Google
Workspace mailbox (Settings → Outreach) and Connecttr sends from it through the Gmail
API (see *Gmail sending* below). Amazon SES isn't used: AWS's acceptable-use policy rules
out unsolicited email.

## Option C: one Lightsail box

```
           https://app.example.com
                     │
             ┌───────┴────────┐  Lightsail instance (Ubuntu 24.04, 2 GB + 2 GB swap)
             │ Caddy (web)    │  TLS, static React app, /api/* → api:8000
             ├────────────────┤
             │ api (FastAPI)  │──────────────┐
             ├────────────────┤              │
             │ engine (Java)  │── Gmail API  │
             └────────────────┘              ▼
                                       MongoDB Atlas (M0)
```

App and API share one origin, so the browser never makes a cross-site request and
session cookies are `SameSite=Lax`.

### First deploy

1. **Domain.** You need one: Google OAuth doesn't accept bare IP addresses as
   redirect URIs, and Caddy needs a name to get a certificate for. Any registrar works.
2. **MongoDB Atlas.** Create a free M0 cluster, a database user, and allow access from
   anywhere (`0.0.0.0/0`) or, after step 4, from the box's static IP only. Copy the
   `mongodb+srv://` connection string.
3. **SSH key for deploys.**
   ```bash
   ssh-keygen -t ed25519 -f connecttr-deploy -N "" -C connecttr-deploy
   ```
4. **Create the box.**
   ```bash
   cd infra/lightsail
   terraform init
   terraform apply -var "ssh_public_key=$(cat ../../connecttr-deploy.pub)"
   ```
   Note the `static_ip` output. Create a DNS A record for your domain pointing at it.
5. **Google Cloud Console** (the same OAuth client as sign-in):
   - Enable the **Gmail API**.
   - OAuth consent screen → scopes: add `gmail.send` and `gmail.readonly`. While the
     app is in *Testing*, add each person who will connect a mailbox as a test user
     (limit 100). Going public with these scopes needs Google's verification, which
     includes a security assessment for `gmail.readonly`; stay in Testing until you
     have paying users.
   - Authorized redirect URIs:
     `https://<domain>/api/auth/callback/google` and
     `https://<domain>/api/mailboxes/google/callback`.
6. **Secrets on the box.**
   ```bash
   scp deploy/.env.prod.example ubuntu@<ip>:/opt/connecttr/.env
   ssh ubuntu@<ip> 'chmod 600 /opt/connecttr/.env && nano /opt/connecttr/.env'
   ```
   Fill in every value. Generate `MAILBOX_TOKEN_KEY` once and keep a copy somewhere
   safe: if it changes, every connected mailbox has to reconnect. Give `JWT_KEY` and
   `UNSUBSCRIBE_KEY` their own values too, so one leaked key can't do every job.

   Backups have their own file, which the app's containers never see:
   ```bash
   scp deploy/backup.env.example ubuntu@<ip>:/opt/connecttr/backup.env
   ssh ubuntu@<ip> 'chmod 600 /opt/connecttr/backup.env && nano /opt/connecttr/backup.env'
   ```
7. **GitHub.** Repository variable `LIGHTSAIL_HOST` = the static IP; optional `SITE_URL` = the full site address (`https://…`), used for link-preview images; repository secret
   `LIGHTSAIL_SSH_KEY` = the contents of `connecttr-deploy` (the private key). Create a
   `production` environment if you want a required reviewer before deploys.
8. **Deploy.** Actions → **Deploy to Lightsail** → Run workflow. It builds the three
   images, pushes them to GitHub Container Registry, copies `deploy/` to the box, pulls
   and restarts, then waits for the API's health check.
9. **Sign in** at `https://<domain>` with an address in `BOOTSTRAP_ADMIN_EMAILS`, then
   Settings → Outreach → **Connect Gmail or Google Workspace**.

### Running it

```bash
ssh ubuntu@<ip>
cd /opt/connecttr
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f --tail 100 engine
docker compose -f docker-compose.prod.yml restart api
```

- **Backups.** Atlas M0 has none, so `backup.sh` runs every night at 03:20 UTC (the
  deploy workflow installs the cron job). It dumps the database, encrypts it with
  `BACKUP_PASSPHRASE` (gpg, AES-256), reads it back to check it, keeps 14 days in
  `/opt/connecttr/backups`, and copies it to an S3-compatible bucket if `BACKUP_S3_BUCKET`
  is set. **Set the bucket**: without it, losing the server loses the backups. Keep the
  passphrase somewhere else as well. The log is `backup.log`. After the first deploy run
  `/opt/connecttr/backup.sh` once by hand and check that it says "backup done".
- **Restore.** `./restore.sh --list`, then `./restore.sh <file>` puts a copy in a separate
  database, `<name>_restored`, to look at. `./restore.sh <file> --into-live` replaces the
  live data (stop `api` and `engine` first; it asks you to confirm).
  *After a restore* anything deleted since that backup is back, including people who asked
  to be erased. Before starting the app again, look up `privacy_erase` and `org_deleted`
  rows newer than the backup in the old database's `audit_logs` (or your request inbox)
  and delete those again.
- **Error alerts.** Set `ALERT_WEBHOOK_URL` (Slack-style) or `ALERT_EMAIL` with Postmark.
  You hear about new errors in the API, an outreach engine that is failing or has been
  silent for 20 minutes, and a backup that failed or hasn't run for 30 hours; at most once an hour
  for each problem. The API sends these, so it can't report that it is down itself: point
  a free uptime checker at `https://<domain>/api/health` for that.
- **Clean-up.** Once a day the API deletes data past the `RETENTION_*` periods and
  organizations whose grace period is over. By hand:
  `docker compose -f docker-compose.prod.yml exec api python -m app.scripts.run_maintenance`
  (`--settings` only prints the periods).
- **Changing a key.** `SECRET_KEY`: people in the middle of signing in have to start again;
  with `JWT_KEY` and `UNSUBSCRIBE_KEY` set, nothing else changes. `JWT_KEY`: signed-in
  browsers renew by themselves. `UNSUBSCRIBE_KEY`: move the old value to
  `UNSUBSCRIBE_KEYS_OLD`, or links in emails already sent stop working.
- **Memory.** The compose file caps the API at 600 MB and the engine at 640 MB; the
  2 GB swap absorbs spikes. If `docker stats` shows them pinned, move to `medium_3_0`
  (4 GB, $24) with `-var bundle_id=medium_3_0`; Lightsail resizes through a snapshot.
- **Database on the box.** `docker compose --profile localdb up -d` runs MongoDB 7
  locally (set `MONGO_URI=mongodb://mongo:27017`). Cheaper than a paid Atlas tier;
  `backup.sh` covers it as well.

### When to move to Fargate

Move when any of these is true: you need deploys without a minute of downtime; the
engine and API need more than 4 GB together; discovery jobs slow the API for users; or
a customer asks about your infrastructure's availability. The steps are under
*Option A* below; point `MONGO_URI` at the same Atlas cluster and nothing is migrated.

## Gmail sending

- **Connect.** Settings → Outreach → Connect. Google asks for permission to send and to
  read mail. Connecttr stores only the refresh token, encrypted with AES-256-GCM under
  `MAILBOX_TOKEN_KEY`, and adds the address to the org's senders.
- **Send.** Email Hub sends and the outreach engine's sequence steps go out through
  `users.messages.send` from that mailbox. Step 2 and later go into the same Gmail
  thread (`threadId`, `In-Reply-To`, `References`). Cold emails carry the footer and
  `List-Unsubscribe` headers, as with Postmark.
- **Replies.** Gmail has no per-message webhook without Pub/Sub, so the engine checks
  every thread it started in the last 30 days, every 5 minutes
  (`OUTREACH_REPLY_POLL_INTERVAL`). A new message from the prospect goes to the API
  (`POST /emailhub/webhooks/gmail/inbound`, `X-API-KEY`), which stops the sequence,
  classifies the reply and drafts the answer. A message from `mailer-daemon` marks the
  lead as bounced. Connecttr only reads threads it started, nothing else in the inbox.
- **Limits.** Gmail allows about 2,000 messages a day for Workspace (500 for a free
  account), but cold email should stay far below that: keep `OUTREACH_DAILY_CAP` around
  30 per mailbox, and warm new mailboxes up.
- **Access revoked.** If the user removes Connecttr in their Google account, the next
  send marks the mailbox *reconnect*; its messages wait (no attempts are used up) until
  someone reconnects it in Settings.
- **Without a connected mailbox** the engine only logs what it would send. Email Hub
  can still send through Postmark from a verified domain.

## Option A: ECS Fargate (scale path)

Infrastructure is Terraform in [`infra/aws/`](../infra/aws); images and the frontend
ship with the **Deploy to AWS** workflow
([`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml)).

### Architecture

```
            https://<id>.cloudfront.net
                       │
                  CloudFront ── /*      ──> S3 (React build, private, OAC)
                       │
                       └──────── /api/* ──> ALB (only CloudFront, with a secret header)
                                              │
              ┌───────────────── VPC, 2 public subnets, no NAT ─────────────────┐
              │  ECS Fargate "api"  (FastAPI, ARM64)          port 8000 from ALB │
              │  ECS Fargate "outreach-engine" (Spring Boot)  no inbound at all  │
              └────────────────────────────────────────────────────────────────┘
                       │ outbound only
          MongoDB Atlas · Gemini · Serper · Scrape.do · Postmark
  Secrets: SSM Parameter Store (SecureString) → injected by ECS · Logs: CloudWatch
  Deploys: GitHub Actions → OIDC role → ECR push → ECS rolling update (circuit breaker rollback)
```

Design choices:
- **One origin.** CloudFront serves the app and proxies `/api/*`, stripping the prefix with
  a CloudFront Function. The browser only ever talks to one HTTPS host, so cookies are
  first-party and there is no CORS. This fixes D2 from docs/09 without buying a domain.
- **No NAT gateway** (~$32/month on its own). Tasks sit in public subnets with public IPs
  for outbound calls; security groups allow nothing inbound except ALB → API.
- **The ALB only answers CloudFront.** Its security group admits CloudFront's origin-facing
  IP ranges, and the listener returns 403 unless the request carries the secret
  `X-Origin-Verify` header that CloudFront adds.
- **Secrets never touch Terraform state or git.** Terraform creates each SSM parameter with
  a placeholder and ignores later changes; you set real values with the AWS CLI.
- **No stored AWS keys in GitHub.** The deploy role trusts GitHub's OIDC provider, limited to
  this repository's `main` and `revamp` branches, with permissions scoped to the two
  ECR repositories, the two ECS services, the bucket and the distribution.
- **Graviton (ARM64) Fargate**, about 20% cheaper; images are built on GitHub's ARM runners.

### Cost while running (us-east-1, approximate)

| Item | Per month |
|---|---|
| Application Load Balancer (hourly + light traffic) | ~$17–20 |
| Fargate ARM: API 0.25 vCPU / 0.5 GB | ~$7 |
| Fargate ARM: engine 0.25 vCPU / 1 GB | ~$9 |
| Public IPv4 addresses (2 tasks + ALB's 2) | ~$15 |
| CloudFront, S3, CloudWatch logs, ECR, SSM | ~$1–3 at demo traffic |
| **Total** | **~$50** |

MongoDB Atlas M0 stays free. To pay nothing between demos, run `terraform destroy` (the
whole stack comes back with `apply` + one deploy), or set `api_desired_count` and
`engine_desired_count` to 0 (the load balancer and IPs still cost ~$25). New AWS accounts
get starter credits that cover a few months of this; check the Billing console.

### First deploy

Needs: an AWS account, the AWS CLI (`aws configure` or `aws sso login`) with admin rights
for the first apply, Terraform ≥ 1.6, and a MongoDB Atlas cluster whose network access
allows 0.0.0.0/0 (Fargate public IPs change on every deploy).

```powershell
cd infra/aws
terraform init
terraform apply            # ~5 min; CloudFront takes the longest
terraform output
```

1. **Secrets.** For each name in `terraform output secret_parameters`, set the real value
   (generate `SECRET_KEY` and `API_SECRET` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`):
   ```powershell
   aws ssm put-parameter --name /connecttr/MONGO_URI --type SecureString --overwrite --value "mongodb+srv://..."
   ```
   Leave the ones you don't use (e.g. `HUNTER_API_KEY`) as `CHANGE_ME`.
2. **GitHub.** In the repository's Settings → Secrets and variables → Actions → **Variables**,
   add each key/value from `terraform output github_actions_variables`.
3. **Google sign-in.** Add `terraform output google_oauth_redirect_uri` to the OAuth
   client's authorized redirect URIs, and the app URL to its JavaScript origins.
4. **Deploy.** Actions tab → *Deploy to AWS* → Run workflow. It builds both images on ARM,
   pushes them to ECR, rolls both services (a failing deploy rolls back on its own), then
   builds the frontend with `REACT_APP_API_BASE=/api`, uploads it and invalidates `index.html`.
5. **Check.** `<app_url>/api/health` returns `{"status": ...}`; sign in at `<app_url>`.
   The engine logs `outreach engine: sender=log ...` in CloudWatch (`/ecs/connecttr/outreach-engine`).

Real email sending stays off (`outreach_sender = "log"`) until the sending channel
(decision 1) is set up; then `terraform apply -var outreach_sender=postmark`.

Non-secret API settings (e.g. `BOOTSTRAP_ADMIN_EMAILS`, `POSTMARK_BROADCAST`,
`INBOUND_DOMAIN`, `SEARCH_PROVIDER`) go in a `terraform.tfvars` (gitignored):

```hcl
api_environment = {
  BOOTSTRAP_ADMIN_EMAILS = "you@example.com"
}
```

### Later improvements

- A custom domain with an ACM certificate (and HTTPS from CloudFront to the ALB).
- Remote Terraform state in S3 with locking (`backend.tf`), needed once more than one person applies.
- Run the discovery jobs on the engine side or a queue (SQS), so an API deploy can't kill them.
- Autoscaling the API on CPU / request count; alarms on 5xx and on `needs_review` messages.
