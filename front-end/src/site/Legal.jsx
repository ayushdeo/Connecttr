import React from "react";
import { Link } from "react-router-dom";
import PublicLayout, { usePageMeta } from "./PublicLayout";
import { SITE, TBC } from "./siteConfig";

// DRAFTS. Written from what the code does on 2026-12-21; every page needs review
// by a qualified lawyer before launch, and every [to be confirmed] marker needs
// a real value (src/site/siteConfig.js). See docs/14-launch-readiness.md.

const T = ({ v }) => (v ? <>{v}</> : <span className="tbc">{TBC}</span>);
const Who = () => <T v={SITE.legalName} />;
const ContactLine = ({ topic = "privacy", email }) => (
  <>
    the <Link to={`/contact?topic=${topic}`}>contact form</Link> (topic “{topic === "privacy" ? "Privacy request" : topic === "security" ? "Report a security issue" : "Something else"}”)
    {email ? <> or <a href={`mailto:${email}`}>{email}</a></> : null}
  </>
);

function Draft() {
  return (
    <p role="note" className="mt-6 border-l-4 pl-4 py-2 text-[0.95rem]" style={{ borderColor: "var(--s-warn)", background: "var(--s-paper-2)" }}>
      <strong>Draft for legal review.</strong> This page describes how Connecttr works today, but it has not yet been
      reviewed by a lawyer and is not final. Bracketed items are still being confirmed.
    </p>
  );
}

const slug = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** Gives every h2 an id, and lists them when a page has enough to be worth skipping through. */
function withContents(children) {
  const list = [];
  const body = React.Children.map(children, (c) => {
    if (c?.type !== "h2" || typeof c.props.children !== "string") return c;
    const id = c.props.id || slug(c.props.children);
    list.push([id, c.props.children]);
    return React.cloneElement(c, { id });
  });
  return { body, list: list.length >= 6 ? list : [] };
}

function Page({ title, description, children, updated = true }) {
  usePageMeta(title, description);
  const { body, list } = withContents(children);
  return (
    <PublicLayout>
      <article className="prose-wrap pt-14 legal">
        <h1 className="serif" style={{ fontSize: "clamp(2rem, 4vw, 2.6rem)", lineHeight: 1.1 }}>{title}</h1>
        {updated && <p className="mono text-[0.82rem] muted mt-3">Last updated {SITE.legalUpdated}</p>}
        <Draft />
        {list.length > 0 && (
          <nav className="page-list" aria-labelledby="contents-title">
            <p id="contents-title">On this page</p>
            <ul>{list.map(([id, text]) => <li key={id}><Link to={`#${id}`}>{text}</Link></li>)}</ul>
          </nav>
        )}
        {body}
      </article>
    </PublicLayout>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function Privacy() {
  return (
    <Page title="Privacy policy" description="What personal data Connecttr collects, where it comes from, who receives it, how long it is kept, and your rights.">
      <h2>Who we are</h2>
      <p>
        Connecttr is operated by <Who />, <T v={SITE.postalAddress} />. This policy covers two groups of people:
        <strong> customers</strong> who sign in and use Connecttr, and <strong>prospects</strong>, the people our customers find and email through it.
      </p>
      <p>
        For customer accounts and our website, we decide how data is used (we are the “controller”). For prospect data,
        our customer decides whom to contact and why; we process that data on their behalf (we are their “processor”).
        If you received an email sent through Connecttr, the sender named in that email is responsible for it, and you can
        also ask us directly (see <Link to="#rights">your rights</Link>).
      </p>

      <h2>What we collect</h2>
      <h3>If you use Connecttr</h3>
      <ul>
        <li><strong>Google account details</strong> when you sign in: name, email address, profile picture and Google account ID. We never see your Google password.</li>
        <li><strong>Sign-in records</strong>: session IDs, the time, your IP address and browser type, used to keep your account secure.</li>
        <li><strong>Organization data</strong>: your organization's name, members, roles and invitations (including the email addresses you invite).</li>
        <li><strong>What you enter</strong>: campaign briefs, your website address, company name, postal address, email signature, sender addresses and booking link.</li>
        <li><strong>Connected mailboxes</strong>: if you connect Gmail, its address and a Google access token (stored encrypted). Connecttr uses it to send the emails you approve and to read replies in the threads it started. It does not read the rest of your mailbox.</li>
        <li><strong>Activity</strong>: an audit log of actions such as invitations, role changes and pipeline moves.</li>
      </ul>
      <h3>If you are a prospect</h3>
      <ul>
        <li><strong>From public web pages and search results</strong>: your name, job title, employer, the company's website and the page where you were found.</li>
        <li><strong>Your work email address</strong>: found on a public page, through an email-finding service (if the customer enabled one), or guessed from the company's usual address pattern. Guessed addresses are marked as guessed.</li>
        <li><strong>AI assessments</strong>: a score of how well your company fits the customer's offer, with a written reason.</li>
        <li><strong>Emails</strong>: the emails sent to you, your replies, how a reply was categorized (for example “question” or “not interested”), and delivery events such as bounces.</li>
        <li><strong>Opens and clicks</strong>: only if the customer turned on tracking (off by default; never for emails sent through Gmail).</li>
        <li><strong>Meetings</strong> you book with the customer through their Cal.com link: name, email and time.</li>
        <li><strong>Opt-outs</strong>: if you unsubscribe or ask not to be contacted, your email address and the reason are kept on a do-not-contact list so you are not emailed again.</li>
      </ul>
      <h3>If you contact us</h3>
      <ul><li>The name, email, company, website and message you send through our contact form.</li></ul>
      <p>We do not use advertising or analytics cookies, and we do not sell personal data. See the <Link to="/cookies">cookie policy</Link>.</p>

      <h2>Why we use it</h2>
      <table>
        <thead><tr><th scope="col">Purpose</th><th scope="col">Data</th><th scope="col">Legal basis (EU/UK)</th></tr></thead>
        <tbody>
          <tr><td>Provide the service you signed up for</td><td>Account, organization, what you enter, mailboxes</td><td>Contract</td></tr>
          <tr><td>Keep accounts secure and prevent abuse</td><td>Sign-in records, audit log</td><td>Legitimate interests</td></tr>
          <tr><td>Find and contact prospects for a customer</td><td>Prospect data</td><td>The customer's basis, usually legitimate interests or consent; we act on their instructions</td></tr>
          <tr><td>Honour opt-outs</td><td>Do-not-contact list</td><td>Legal obligation and legitimate interests</td></tr>
          <tr><td>Answer messages</td><td>Contact form</td><td>Legitimate interests</td></tr>
        </tbody>
      </table>
      <p>We don't make decisions about people that have legal or similarly significant effects based only on automated processing. AI scores and drafts are suggestions a customer reviews before acting.</p>

      <h2>Who receives it</h2>
      <p>We share data only with the providers that run parts of the service:</p>
      <table>
        <thead><tr><th scope="col">Provider</th><th scope="col">What for</th><th scope="col">Data</th></tr></thead>
        <tbody>
          <tr><td>Amazon Web Services</td><td>Hosting the application</td><td>All data passes through it</td></tr>
          <tr><td>MongoDB Atlas</td><td>Database</td><td>All stored data</td></tr>
          <tr><td>Google</td><td>Sign-in; sending and reading replies through connected Gmail mailboxes</td><td>Account details; emails sent and replies</td></tr>
          <tr><td><T v={null} /> (AI model provider; currently Google Gemini)</td><td>Writing briefs, scoring companies, drafting and categorizing emails</td><td>Briefs, prospect details, email text</td></tr>
          <tr><td>Serper.dev, Scrape.do</td><td>Web search and loading public web pages</td><td>Search terms and page addresses</td></tr>
          <tr><td>Hunter.io (if enabled)</td><td>Finding work email addresses</td><td>Company domain and prospect name</td></tr>
          <tr><td>Postmark (if used)</td><td>Sending email from verified domains and invitation emails</td><td>Email content and recipients</td></tr>
          <tr><td>Cal.com (customer's own account)</td><td>Booking notifications</td><td>Meeting details</td></tr>
        </tbody>
      </table>
      <p>
        Some of these providers are in the United States. Where EU or UK data is transferred, we rely on <T v={null} />
        (for example the providers' Standard Contractual Clauses or the EU–US Data Privacy Framework).
      </p>

      <h2>How long we keep it</h2>
      <ul>
        <li>Contact form messages: 12 months, then deleted automatically.</li>
        <li>Prospects and their emails, replies and meetings: until 12 months pass with no activity, unless the customer picks a different period or has marked the prospect as won. Customers can delete individual prospects at any time.</li>
        <li>Search results that were never added as prospects: 90 days.</li>
        <li>Statistics such as sends, opens and replies: at most 24 months. Audit log: 12 months. Sign-in sessions: until 30 days after they were last used.</li>
        <li>Do-not-contact entries: for as long as the customer's account exists, so the opt-out keeps working.</li>
        <li>Closing an account: an owner can delete the organization in its settings. After a 7-day grace period we delete its campaigns, prospects, emails, mailbox tokens and member accounts. A record that the deletion happened, without personal data, stays for 12 months.</li>
        <li>People removed from an organization: their account details are deleted 30 days later.</li>
        <li>Backups: encrypted copies may hold deleted data for up to 14 more days. <T v={null} /></li>
      </ul>

      <h2 id="rights">Your rights</h2>
      <p>
        Depending on where you live, you can ask to see the data we hold about you, get a copy, correct it, delete it,
        or object to its use, including for direct marketing (which we always honour). To do so, use <ContactLine email={SITE.privacyEmail} />.
        We may ask you to confirm that the email address is yours. We aim to respond within 30 days. Prospects can also
        unsubscribe with the link in any email sent through Connecttr.
      </p>
      <p>If you're in the EU or UK, you can complain to your data protection authority. California residents have the rights described in the CCPA, and we don't sell or share personal information for cross-context advertising.</p>

      <h2>Security</h2>
      <p>See our <Link to="/security">security page</Link> for how data is protected.</p>

      <h2>Children</h2>
      <p>Connecttr is a business tool and isn't meant for anyone under 18.</p>

      <h2>Changes</h2>
      <p>We'll update the date at the top when this policy changes and tell customers by email about material changes.</p>
    </Page>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function Terms() {
  return (
    <Page title="Terms of service" description="The terms for using Connecttr during invite-only early access.">
      <h2>1. Who these terms are between</h2>
      <p>These terms are between <Who /> (“we”) and the organization that uses Connecttr (“you”). The person accepting them confirms they can bind that organization.</p>

      <h2>2. Early access</h2>
      <p>
        Connecttr is in invite-only early access. It is provided without charge, may change or be interrupted, and may lose
        features. We'll give reasonable notice before early access ends and before any paid plan applies to you; no fee will
        be charged without your explicit agreement to a price.
      </p>

      <h2>3. Your account</h2>
      <p>You sign in with Google and are responsible for who you invite and for activity under your organization. Tell us promptly about any unauthorized use.</p>

      <h2>4. Your data and your outreach</h2>
      <ul>
        <li>You own what you put into Connecttr. You let us process it to provide the service, as described in the <Link to="/privacy">privacy policy</Link>.</li>
        <li>For prospect data, you are the controller and we are your processor. A data processing agreement is <T v={null} />.</li>
        <li>You are responsible for having a lawful basis to contact each person, for the accuracy of what you send, and for following the email and privacy laws that apply to you and your recipients.</li>
        <li>You must follow the <Link to="/acceptable-use">acceptable use policy</Link>. We may suspend sending, or an account, to stop a breach of it.</li>
      </ul>

      <h2>5. AI output</h2>
      <p>Connecttr uses AI to score companies and draft emails. Output can be wrong. Review every draft before you approve it; you are responsible for what you send.</p>

      <h2>6. Third-party services</h2>
      <p>Connecting Gmail or Cal.com is governed by those services' own terms. If Google revokes access, sending from that mailbox stops until you reconnect it.</p>

      <h2>7. Ending</h2>
      <p>You can stop using Connecttr at any time. We can end early access with <T v={null} /> notice. After an account closes we delete its data within <T v={null} />, except opt-out records we must keep.</p>

      <h2>8. Liability</h2>
      <p>
        To the extent the law allows, the service is provided “as is” during early access, and neither party is liable for
        indirect or consequential losses. Total liability is limited to <T v={null} />. Nothing limits liability that can't be limited by law.
      </p>

      <h2>9. Law</h2>
      <p>These terms are governed by the laws of <T v={SITE.jurisdiction} />.</p>

      <h2>10. Contact</h2>
      <p>Notices: <T v={SITE.postalAddress} />, or through the <Link to="/contact?topic=other">contact form</Link>.</p>
    </Page>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function AcceptableUse() {
  return (
    <Page title="Acceptable use policy" description="What you may and may not do with Connecttr, including the rules for cold email.">
      <p>
        Connecttr helps you write to a small number of businesses that are likely to need what you sell. These rules apply
        to everyone using it. “B2B” does not exempt outreach from email or privacy law.
      </p>

      <h2>You must</h2>
      <ul>
        <li>Send only from mailboxes and domains you control, under your real name and business name.</li>
        <li>Use subject lines that match the content. Don't make a first email look like a reply or a forward.</li>
        <li>Keep the postal address and unsubscribe link Connecttr adds, and never contact someone again after they opt out.</li>
        <li>
          Have a lawful basis for each person you contact under the laws where they are. Rules differ: for example, Canada
          (CASL) and Australia generally require consent or a narrow exception for published business addresses; Germany
          and several other EU countries require prior consent even for business email; the UK allows email to corporate
          addresses but not to sole traders without consent; the US requires an opt-out and a postal address (CAN-SPAM).
          If you're unsure, don't send.
        </li>
        <li>Contact people about something relevant to their work role.</li>
      </ul>

      <h2>You must not</h2>
      <ul>
        <li>Upload or buy lists of addresses you don't have the right to use, or email personal (non-work) addresses.</li>
        <li>Email people in a way that's harassing, misleading, discriminatory, or about illegal, adult, gambling, crypto-investment, weapons, or debt-collection offers.</li>
        <li>Impersonate anyone, or hide or falsify who an email is from.</li>
        <li>Try to get around daily limits, the approval queue, the do-not-contact list, or unsubscribe handling, including by spreading the same outreach across many mailboxes.</li>
        <li>Collect sensitive data (health, religion, politics, sexuality, criminal records) about prospects.</li>
        <li>Probe, scan or load-test Connecttr, or access another organization's data. Report security issues through the <Link to="/contact?topic=security">contact form</Link> instead.</li>
      </ul>

      <h2>What we do</h2>
      <p>
        We may pause sending, cancel queued emails, or suspend an account that breaks these rules or causes high bounce or
        complaint rates, usually after contacting you first. Serious or repeated breaches end the account.
      </p>
    </Page>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function Cookies() {
  return (
    <Page title="Cookie policy" description="Connecttr only uses cookies and storage that are needed to sign you in and remember your theme.">
      <p>
        Connecttr uses no advertising, analytics or tracking cookies, and loads no third-party scripts or fonts. Because the
        storage below is strictly necessary or remembers a choice you made, we don't show a consent banner.
      </p>
      <table>
        <thead><tr><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Purpose</th><th scope="col">Lasts</th></tr></thead>
        <tbody>
          <tr><td className="mono">__Host-access_token</td><td>Cookie (HTTP-only)</td><td>Keeps you signed in</td><td>30 minutes</td></tr>
          <tr><td className="mono">__Host-refresh_token</td><td>Cookie (HTTP-only)</td><td>Renews your sign-in without asking again</td><td>30 days after your last visit, 90 days at most, or until you sign out</td></tr>
          <tr><td className="mono">__Host-session</td><td>Cookie (HTTP-only)</td><td>Protects the Google sign-in step against forgery</td><td>During sign-in</td></tr>
          <tr><td className="mono">__Host-mailbox_connect</td><td>Cookie (HTTP-only)</td><td>Makes sure only you can finish connecting a Gmail mailbox</td><td>10 minutes</td></tr>
          <tr><td className="mono">connecttr-theme</td><td>Local storage</td><td>Remembers light or dark theme</td><td>Until you clear it</td></tr>
        </tbody>
      </table>
      <p>
        Emails sent through Connecttr from a verified domain can contain an open-tracking image and tracked links, but only
        if the sending organization turns tracking on. It is off by default, and Gmail sends never include it.
      </p>
      <p>If we ever add optional cookies, we'll ask first and you'll be able to change your choice here.</p>
    </Page>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function Security() {
  return (
    <Page title="Security" description="How Connecttr protects customer and prospect data, and how to report a security issue.">
      <p>
        This page lists the controls that are built into Connecttr. Items marked <span className="tbc">{TBC}</span> depend
        on the production setup and will be confirmed once it is verified. We hold no security certifications.
      </p>

      <h2>Report a vulnerability</h2>
      <p>
        Use <ContactLine topic="security" email={SITE.securityEmail} />. Please give us a reasonable time to fix an issue before
        publishing it, and don't access other people's data or disrupt the service while testing. We don't run a paid bug bounty.
      </p>

      <h2>Accounts and access</h2>
      <ul>
        <li>Sign-in is through Google only; Connecttr stores no passwords.</li>
        <li>Sessions use HTTP-only, Secure cookies. Access is renewed every 30 minutes with a token that works once; if an old one is used again later, the session ends.</li>
        <li>Signing out ends the session at once. You can see where you're signed in and sign out other browsers in Settings. Sessions end after 30 days without use, and after 90 days in any case.</li>
        <li>People removed from an organization lose access immediately.</li>
        <li>Every organization's data is separated on the server, and automated tests check that one organization can't read or change another's.</li>
        <li>Roles (owner, admin, member) limit who can change settings, invite people and connect mailboxes.</li>
      </ul>

      <h2>Data protection</h2>
      <ul>
        <li>Connections to Connecttr use HTTPS with TLS 1.2 or 1.3. <span className="tbc">{TBC}</span></li>
        <li>Google tokens for connected mailboxes are encrypted in the application with AES-256-GCM before they're stored; the key is kept outside the database.</li>
        <li>The database is hosted on MongoDB Atlas with storage encryption at rest. <span className="tbc">{TBC}</span></li>
        <li>Backups run nightly, are encrypted with AES-256 before they are stored, and are deleted after 14 days. <span className="tbc">{TBC}</span></li>
        <li>Sessions, unsubscribe links and mailbox connections are each signed with a different key.</li>
        <li>Connecttr reads only the Gmail threads it started, not the rest of a mailbox.</li>
      </ul>

      <h2>Application safeguards</h2>
      <ul>
        <li>A Content Security Policy lets the site run only its own scripts and stops other sites from framing it.</li>
        <li>Website addresses given to Connecttr are checked, so it can't be made to open addresses inside our own network.</li>
        <li>Rate limits across the API, stricter on sign-in, AI and public endpoints, and daily limits for each organization.</li>
        <li>Cold email pauses automatically for an organization whose bounce or spam-complaint rate gets too high.</li>
        <li>Unexpected errors alert us; alerts leave out the data that was being processed.</li>
        <li>Incoming webhooks are authenticated (shared secret, HTTP Basic or HMAC signature, depending on the sender).</li>
        <li>Requests that change data must come from Connecttr's own site.</li>
        <li>Error messages don't reveal internal details; secrets are kept out of the code repository and logs.</li>
      </ul>

      <h2>Post-quantum cryptography</h2>
      <p>
        We don't claim to be “quantum safe”. Our assessment: the data we hold is business contact information and email
        text that is mostly short-lived, and stored secrets use AES-256, which is not meaningfully weakened by known quantum
        attacks. The main long-term risk is recorded traffic being decrypted later. Our web server software supports the
        hybrid post-quantum key exchange standardized by NIST (ML-KEM, FIPS 203) for browsers that offer it; whether it is
        active in production is <span className="tbc">{TBC}</span>. We'll follow our hosting and database providers as
        they adopt NIST's post-quantum standards, and we don't use custom cryptography.
      </p>

      <h2>Incidents</h2>
      <p>If a breach affects your data, we'll notify affected customers without undue delay and within the time the law requires (for example 72 hours to regulators under GDPR, where it applies).</p>
    </Page>
  );
}

// ───────────────────────────────────────────────────────────────────────────────

export function Accessibility() {
  return (
    <Page title="Accessibility" description="Connecttr's accessibility goal, known issues, and how to tell us about barriers.">
      <p>
        We aim for Connecttr's website and app to meet the Web Content Accessibility Guidelines (WCAG) 2.2 at level AA.
        We haven't had an independent audit, so we don't claim conformance yet.
      </p>
      <h2>What we've done</h2>
      <ul>
        <li>Keyboard access with visible focus, and a “skip to content” link.</li>
        <li>Text and controls checked against AA contrast in light and dark themes on the public site.</li>
        <li>Form fields with labels, and errors that say what to fix.</li>
        <li>Pages that work when zoomed to 400% and on small screens, and no motion when your system asks for reduced motion.</li>
      </ul>
      <h2>Known issues</h2>
      <ul>
        <li>Some app screens (campaign setup, Email Hub) have not been fully checked with screen readers.</li>
        <li>The pipeline board's drag and drop has a keyboard alternative (a stage menu on each card), but the drag itself is mouse or touch only.</li>
        <li>Charts in Analytics don't yet have a table alternative for every chart.</li>
      </ul>
      <h2>Tell us about a barrier</h2>
      <p>Use the <Link to="/contact?topic=support">contact form</Link> and describe the page and what happened. We'll reply and, where we can, offer another way to get what you need while we fix it.</p>
    </Page>
  );
}
