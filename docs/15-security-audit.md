# 15. Security audit, December 2026

A review of the website, API, outreach engine, hosting and build pipeline against the
[OWASP Top 10](https://owasp.org/www-project-top-ten/) and the common baseline for SaaS
products. Done by reading the code and testing it, not by an outside firm. It is **not a
penetration test and not a certification** (SOC 2, ISO 27001): don't describe it as either.

## Found and fixed

| # | Severity | Problem | Fix | Test |
|---|---|---|---|---|
| 1 | High | **Internal addresses could be fetched (SSRF).** "Analyze my website" and the email finder opened any address, including cloud metadata and the database port, and followed redirects there. | `core/safe_fetch.py`: only public addresses on ports 80/443, checked where the connection is opened, so redirects and DNS tricks are covered. 3 MB and time limits. | `test_security.py`, web addresses |
| 2 | High | **Someone else's Gmail could be attached to an attacker's organization.** The Google consent link worked in any browser, so it could be sent to a victim. | The link only completes in the browser that started it. | `test_mailbox_consent_link…` |
| 3 | High | **An account could pass to the wrong person.** Sign-in matched on email alone, without checking that Google had verified it or that it was the same Google account. | Verified email required; a different Google account with the same address is refused and logged. | `test_another_google_account…` |
| 4 | Medium | **Signing out left access open for up to 30 minutes** to anyone holding a copied token, and there was no way to end other sessions. | Access is tied to a live session: sign-out and removal from an organization act at once. Settings lists sessions and can end them. 90-day maximum. | sessions tests |
| 5 | Medium | **A stolen renewal token wasn't noticed.** | Tokens work once. Reuse ends the session and is logged (60-second allowance for parallel tabs). | `test_reused_refresh_token…` |
| 6 | Medium | **The Scrape.do key could reach users.** It was sent over plain HTTP, and connection errors containing it were logged and shown as the reason a search failed. | HTTPS; errors no longer carry the address; users get plain messages. | `test_search_errors…` |
| 7 | Medium | **The general rate limit didn't work.** It was configured but never applied, so routes without their own limit had none. | 600 requests a minute per address on everything except webhooks and health checks. | `test_routes_without…` |
| 8 | Medium | **No limit on request size**, so large bodies could exhaust the server's memory. | 2 MB (40 MB for email webhooks), plus length limits on fields. | `test_oversized…` |
| 9 | Medium | **Vulnerable or abandoned packages**: python-jose, ecdsa, markdownify, 11 unused frontend packages, build tools listed as shipped code, Node 20 image past end of life. | Replaced, removed or updated. | CI: `pip-audit`, `npm audit` |
| 10 | Low | The API published its full route list at `/docs` in production. | Off in production. | `test_production_hides…` |
| 11 | Low | Campaign website links could hold `javascript:` addresses. | Web addresses only. | `test_campaign_links…` |
| 12 | Low | Security headers were missing on refusals and errors, HSTS depended on a Render variable, customer data could be cached, and the AWS CloudFront setup sent none. | One set everywhere. The site's Content-Security-Policy no longer allows inline styles or images from any site. | `deploy/test-hosting.sh` |
| 13 | Low | Containers ran with more rights than needed; build steps used movable version tags; the deploy trusted whichever server answered. | Read-only, no extra privileges; pinned to exact commits; optional pinned server key. | `deploy/test-hosting.sh` |
| 14 | Low | Crafted text could stall some checks for a long time, and a booking ID from Cal.com could act as a database query within the same organization. Found by CodeQL. | Faster patterns, bounded input, IDs forced to text. | `test_hostile_text…`, `test_booking_ids…` |

## Already in place

Google-only sign-in (no passwords stored), organization separation with tests, roles,
cross-site write protection, AES-256-GCM for mailbox tokens, a separate key per purpose,
authenticated webhooks, audit log, encrypted backups with a restore test, error alerts
without personal data, no working secrets in the current code.

## Still open

| Item | Who | Notes |
|---|---|---|
| Turn on secret scanning, push protection and Dependabot security updates | Repository owner | GitHub → Settings → Advanced Security. Free for public repositories. |
| `LIGHTSAIL_HOST_KEY` repository variable | Owner, at first deploy | See the top of `deploy-lightsail.yml`. |
| Confirm the old Scrape.do token is dead | Owner | It was hardcoded until August 2026 and is still in the public git history. The roadmap records it as replaced; check in Scrape.do that the old one is refused. An earlier version of this page wrongly said the history held no secrets. |
| 2-Step Verification on the Google, GitHub, AWS, Atlas and domain accounts | Owner | The accounts that control everything else. |
| Atlas: allow only the server's address; a database user limited to this database | Owner, at first deploy | |
| react-router 6 has four advisories, fixed only in version 7 | Later | Three need link targets controlled by an attacker or server rendering, which this app doesn't have. The fourth (slow matching of very long addresses) only slows the visitor's own browser. |
| Build tools (`react-scripts`) have open advisories | Later | They run at build time only. Moving to Vite removes them. |
| Rate limits are counted per API process | When running more than one | Needs a shared store such as Redis (Fargate setup). |
| Fargate: CloudFront to load balancer is HTTP | Before using that setup | Needs a domain and certificate. |
| A removed member's connected Gmail stays connected to the organization | Product decision | An admin can disconnect it in Settings. |
| Text from websites and replies goes to the AI model (prompt injection) | Accepted for now | The model has no tools, and a person approves outreach before it is sent. |
| Independent penetration test | Before larger customers | |

## Keeping it that way

- CI fails on known vulnerabilities in shipped packages, and checks the headers and
  container restrictions on the real config. CodeQL scans the code on every push and weekly.
- `.github/dependabot.yml` opens weekly updates. GitHub reads it, and the weekly CodeQL
  run, from the default branch, so both start once this is merged to `main`.
- `/.well-known/security.txt` says where to report problems. Its `Expires` date
  (`deploy/Caddyfile`) must be renewed before December 2027; CI fails once it has passed.
- The Content-Security-Policy lives in three files (`deploy/Caddyfile`,
  `front-end/Caddyfile.static`, `infra/aws/frontend.tf`). Change them together.

## When this is deployed

Everyone signs in once more, because the session cookies have new names.
