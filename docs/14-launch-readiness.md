# 14. Launch readiness: privacy, outreach compliance, security, accessibility

The later security audit, with newer fixes than the list below, is in [15](15-security-audit.md).

Audit of 2026-12-17. This is an engineering review, not legal advice. Everything
marked **needs counsel** should be checked by a lawyer in the countries you sell to
and the countries you email into before real prospects are contacted.

## What the product is (as built)

Connecttr is a prospecting and outreach tool for B2B service firms (agencies,
studios, consultancies). A customer describes what they sell; the app searches the
web for companies that fit, scores them with an LLM, finds or guesses a work email,
drafts 1–3-step sequences that a person approves, sends them from the customer's own
Gmail or Google Workspace mailbox, sorts replies, drafts answers with a booking link,
and tracks meetings on a pipeline board.

- **Who signs in:** invited users only, through Google. Roles: owner, admin, member.
- **Billing:** none. Early access is free and the site states no prices.
- **Not offered:** CRM sync, Microsoft 365 mailboxes, phone numbers, LinkedIn automation.

## Data map

| Data | Whose | Source | Where stored | Vendors that see it | Retention now |
|---|---|---|---|---|---|
| Name, email, photo, Google ID | Customer users | Google sign-in | `users` | Google, MongoDB Atlas, AWS | Until the org is deleted; 30 days after being removed from one |
| Session IP + user agent | Customer users | Requests | `sessions` | Atlas, AWS | Until logout, or 30 days after last use |
| Audit log | Customer users | App actions | `audit_logs` | Atlas | 12 months |
| Brief, outreach settings, postal address | Customer org | Customer | `campaigns`, `outreach_settings` | Atlas, Gemini (brief text) | Until the org is deleted |
| Gmail refresh token | Customer mailbox | Google OAuth | `mailboxes` (AES-256-GCM) | Google, Atlas | Until disconnected |
| Company name, domain, web text | Prospects (companies) | Public web via Serper, Scrape.do | `lead_candidates`, `leads` | Serper, Scrape.do, Gemini | 90 days if unused; otherwise as leads |
| Name, role, work email (found or guessed) | Prospects (people) | Public web, pattern guessing, optional Hunter.io | `leads` | Hunter.io (if enabled), Gemini, Atlas | 12 months without activity (org can change); erasable |
| Emails sent and received, reply text, category | Prospects | Gmail / Postmark | `emails`, `outbound_messages` | Google, Postmark (optional), Gemini | With the lead; erasable per person |
| Opens and clicks | Prospects | Postmark (only if the org turns tracking on) | `events` | Postmark | 24 months |
| Meetings | Prospects | Cal.com webhook | `meetings` | Cal.com | With the lead; erasable per person |
| Opt-outs | Prospects | Unsubscribe, bounce, complaint, erasure | `suppressions` (email + reason only) | Atlas | Kept so they aren't contacted again |
| Contact form | Site visitors | Form | `contact_requests` | Atlas, Postmark (notification, optional) | **12 months (TTL index)** |

Roles: Connecttr is a **processor** for the prospect data its customers collect and
email, and a **controller** for its own users, contact-form senders and site. This split
needs a Data Processing Agreement (DPA) with each customer (**needs counsel**).

## Jurisdictions that matter

"B2B" is not an exemption in most of these.

| Where the recipient is | Cold B2B email rule, simplified | What the product does |
|---|---|---|
| United States | CAN-SPAM: opt-out allowed; accurate headers and subject; postal address; working unsubscribe honoured within 10 business days | Footer with address + unsubscribe, one-click List-Unsubscribe, honest-subject check, suppression list |
| EU / EEA | GDPR legitimate interest needs a documented balancing test, plus an Art. 14 notice (who you are, where you got the data, rights). ePrivacy rules vary by country; **Germany** and some others generally require prior consent even for business email | Acceptable-use policy says so; customers must accept it before cold email unlocks. Footer says where the address came from (Art. 14, partly; see gaps) |
| United Kingdom | PECR: corporate addresses are OK with an opt-out; sole traders and partnerships need consent. UK GDPR applies as in the EU | Same as EU |
| Canada | CASL: consent needed (implied consent is narrow, e.g. a conspicuously published address relevant to the role) | Policy warns; no technical block |
| Australia | Spam Act: consent needed (inferred consent is narrow) | Policy warns; no technical block |
| California | CCPA/CPRA: the B2B exemption ended 1 Jan 2023; notice at collection, access and deletion rights apply to prospects | Export and erasure now exist; **privacy notice needs counsel** |

**Decision needed:** which countries customers may email. A country allow-list on
leads would turn the policy into an enforced rule.

## What changed in this pass

**Product and outreach**
- Cold email stays locked until an owner or admin accepts the acceptable-use rules
  (`outreach_ack_at`), as well as having a postal address set (`app/services/outreach_settings.py`).
- First emails can't use a "Re:", "Fwd:" or similar prefix (CAN-SPAM deceptive subject);
  AI drafts have it stripped (`subject_problem`, `strip_fake_thread`).
- Postmark open/click tracking is **off by default** and an org-level opt-in; the Java
  engine never tracks; Gmail sending never tracks (`postmark_client.py`, `PostmarkEmailSender.java`).
- Prospect export (`GET /privacy/leads/{id}/export`) and erasure (`DELETE /privacy/leads/{id}`),
  owner/admin only, audited; erasure keeps only the address on the do-not-contact list
  unless told otherwise (`app/api/privacy.py`). Buttons in Email Hub.

**Security**
- Cross-site write protection: cookie-authenticated POST/PUT/PATCH/DELETE from another
  origin (or `Sec-Fetch-Site: cross-site`) get 403 (`app/main.py`).
- Unexpected errors return a generic message and are logged; no stack traces or
  connection strings reach the client.
- Rate limits on the LLM- and search-cost endpoints: analyze 20/h, discover 10/h,
  sequence generation 60/h, reply classify/draft 120/h; contact form 5/h.
- Uvicorn trusts `X-Forwarded-For` only from private networks (`FORWARDED_ALLOW_IPS`),
  so clients can't spoof their IP to dodge limits.
- Content-Security-Policy on the app (Caddy) and the API; no inline scripts in the build
  (`INLINE_RUNTIME_CHUNK=false`); `X-Frame-Options DENY`, `Permissions-Policy`.

**Site and accessibility**
- New public site in `front-end/src/site/` (IBM Plex, self-hosted; no Google Fonts call).
  Removed: invented customer logos, case studies, statistics, testimonials, a $99 price,
  "100% verified emails", CRM integrations, careers and changelog pages, an unsourced
  analyst quote on the sign-in page.
- 404, 403 and crash pages; loading state announced to screen readers.
- Contact form with validation, error summary, honeypot, rate-limit message, success state.
- Draft privacy policy, terms, acceptable use, cookies, security and accessibility pages,
  each marked "Draft for legal review" with unknown facts shown as **[to be confirmed]**
  (`front-end/src/site/siteConfig.js`).
- Fixed a broken Save button in Settings → Outreach (`api.put` didn't exist).

## Remaining gaps, highest first

1. **LLM data use (high).** Gemini's free tier lets Google use prompts and responses to
   improve its products, with human review. Prospect names, emails and reply text go
   through it. Move to a paid tier (or another provider with no-training terms) before
   real data. `back-end/app/services/llm_client.py`.
2. **Offsite copy of backups (high until set).** The nightly backup exists, but it leaves
   the server only when `BACKUP_S3_BUCKET` is set in `backup.env`.
3. **Fargate cookies are `SameSite=None` (medium).** Now covered by the Origin check, but
   prefer one origin + `Lax` there too.
4. **App screens not audited for accessibility (medium).** Only the public site was
   checked with axe. Known: the app's dark theme uses `#663399` text on near-black
   (about 2.3:1); charts have no table alternative.
5. **Full Art. 14 notice (medium, needs counsel).** The footer line names the source and how
   to ask or object. The law also wants purposes, legal basis and retention; customers can
   link their own privacy notice (Settings → Outreach), but nothing forces them to.
6. **Restoring a backup brings back erased people (low).** They have to be erased again; see
   "After a restore" in `docs/13-aws-deployment.md`.

## Closed on 2026-12-21

| Was a gap | Now | Where |
|---|---|---|
| No source notice | Every cold email says where the address came from, using only what the lead record supports; on by default, per-org switch and privacy link | `outreach_settings.source_notice` |
| No org deletion | Owner schedules it, sending stops at once, 7 days to cancel, then everything is deleted and Google tokens are revoked. A test fails if new code stores data in a collection deletion doesn't know | `org_deletion.py`, `org_lifecycle.py` |
| No retention periods | Daily job. Prospects: 12 months without activity (each org can pick 1 month to 10 years; Won deals stay). Unused search results 90 days, events 24 months, audit log 12 months, expired sessions daily | `maintenance.py` |
| No backups | Nightly, encrypted, checked, 14 days, optional S3 copy, restore script; CI backs up and restores a real MongoDB | `deploy/backup.sh`, `restore.sh` |
| No per-org limits | Per day: 200 cold emails (Email Hub and sequences together), 10 lead searches, 500 AI jobs; override per org with `limits` on the organization document | `org_limits.py`, `OrgGate.java` |
| No reputation brake | Cold email pauses for the whole org above 8% bounces (5+) or 0.3% complaints (2+) in 7 days; an admin resumes it. Admins can also pause by hand. Complaints are only visible for Postmark sends: Gmail doesn't report them | same |
| One key for everything | Separate keys for sessions, unsubscribe links, sign-in and mailbox connection (HKDF); `JWT_KEY` and `UNSUBSCRIBE_KEY` can be fully independent | `config.py` |
| No error monitoring | Grouped in `error_reports`, alerts by webhook or email without the values being processed; watches the engine and backups too | `error_alerts.py` |

Also fixed while there: access tokens were valid for 30 days although their cookie lasted 30
minutes (now both 30 minutes), and refresh sessions never expired on the server (now 30 days
after last use).

## Post-quantum note

- **At rest:** AES-256-GCM (mailbox tokens) and Atlas encryption at rest are not
  meaningfully weakened by known quantum attacks.
- **In transit:** Caddy built with Go 1.24+ offers the hybrid `X25519MLKEM768` key
  exchange (ML-KEM, NIST FIPS 203) by default for browsers that support it. Verify on
  the live domain (Chrome DevTools → Security shows the key exchange). The links from
  Caddy to Atlas, Google and other vendors depend on those vendors.
- **Don't claim** "quantum-safe" or "quantum-secure". The security page says only what
  is configured and how to check it. No custom cryptography was added.

## Facts and decisions needed from you

1. Legal entity name, registered address, governing law.
2. Postal address for the site and the contact, privacy and security mailboxes.
3. Countries customers may email into (see the table above).
4. Whether the default retention periods suit you (table above; `RETENTION_*` settings).
5. Pricing, when you have it (the pricing page lists what will be stated).
6. LLM provider and tier for production.
7. Whether you'll sign DPAs and which transfer mechanism (EU SCCs / UK IDTA / DPF).
8. Who answers privacy and security reports, and how fast.

## Claims and text that need human verification

- All of `front-end/src/site/Legal.jsx` (privacy, terms, acceptable use, cookies,
  security, accessibility): drafts, **needs counsel**.
- Security page: TLS versions, Atlas encryption at rest and backups are marked
  [to be confirmed] until the deploy exists.
- Home page safeguards list: matches code as of this commit; re-check if defaults change
  (daily limit 30, tracking off, approval required).
- Contact form note "delete them after 12 months": enforced by the TTL index only after
  `create_indexes` runs on the production database.

## How it was tested

- Backend (17 December): `pytest` 121 passed (12 new in `tests/test_launch_safeguards.py`); ruff E9/F821 clean.
- Frontend: 5 Jest tests (`src/site/site.test.jsx`), now run in CI; production build compiles.
- Browser: axe-core 4.10 (WCAG 2.0/2.1/2.2 A and AA plus best practice) on 12 public
  pages in light and dark: 0 violations. Keyboard: skip link, focus order, form errors
  and submit by keyboard; no horizontal scroll at 375 px; contrast of every text/background
  pair computed (lowest 5.7:1).
- Not tested: screen readers (NVDA, VoiceOver), the app screens with axe, the live
  deploy's headers and TLS.
