# 13. Deploying on AWS

Infrastructure is Terraform in [`infra/aws/`](../infra/aws); images and the frontend
ship with the **Deploy to AWS** GitHub Actions workflow
([`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml)). Nothing has been
created on AWS yet: this page is the runbook for doing it.

## Architecture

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

## Cost while running (us-east-1, approximate)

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

## First deploy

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

## Later improvements

- A custom domain with an ACM certificate (and HTTPS from CloudFront to the ALB).
- Remote Terraform state in S3 with locking (`backend.tf`), needed once more than one person applies.
- Run the discovery jobs on the engine side or a queue (SQS), so an API deploy can't kill them.
- Autoscaling the API on CPU / request count; alarms on 5xx and on `needs_review` messages.
