import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import PublicLayout, { usePageMeta } from "./PublicLayout";

// Every claim on this page describes something the product does today
// (see docs/14-launch-readiness.md, "Claims on the public site").

const STEPS = [
  {
    label: "Brief",
    title: "Describe what you sell",
    body: "Paste your website or a few lines about your services. Connecttr turns it into a brief: what you offer, who buys it, and the searches it will run. You can edit all of it.",
  },
  {
    label: "Discovery",
    title: "Review companies that fit",
    body: "It searches the public web and scores each company against your brief, with the reason it gave. You keep or drop each one. Contact addresses are found or guessed from the company's domain, and guessed ones are marked.",
  },
  {
    label: "Sequences",
    title: "Approve every email",
    body: "For each lead it drafts up to three short emails. They wait in an approval queue until you approve, edit or cancel them. Nothing is sent on its own.",
  },
  {
    label: "Sending",
    title: "Send from your own mailbox",
    body: "Approved emails go out from the Gmail or Google Workspace mailbox you connect, up to a daily limit per mailbox. Follow-ups stay in the same thread. A reply, bounce or unsubscribe stops the sequence.",
  },
  {
    label: "Replies",
    title: "Answer replies and book meetings",
    body: "Replies are sorted (interested, question, not now, referral, unsubscribe) and come with a drafted answer that includes your booking link. Meetings booked through Cal.com appear on the pipeline board.",
  },
];

const SAFEGUARDS = [
  ["Nothing sends without approval", "Every generated email starts as a draft in your queue."],
  ["Postal address and unsubscribe", "Added to every cold email, with one-click unsubscribe headers. Cold sending stays locked until your address is set."],
  ["One do-not-contact list", "Unsubscribes, bounces and spam complaints are honoured across all of your campaigns."],
  ["Tracking is off by default", "Open and click tracking only runs if an admin turns it on. Gmail sends carry no tracking at all."],
  ["Daily limits", "Each connected mailbox sends at most 30 emails a day unless you change it."],
  ["Honest subject lines", "A first email can't pretend to be a reply or a forward (no “Re:” or “Fwd:”)."],
];

function ApprovalPreview() {
  return (
    <figure className="m-0">
      <div role="img" aria-label="Example of an email waiting in the approval queue: step 1 of 3 to a fictional prospect, with the sender's postal address and an unsubscribe link in the footer, and Approve, Edit and Cancel actions."
        className="border rule" style={{ borderRadius: 8, background: "var(--s-paper)", boxShadow: "0 1px 0 var(--s-rule), 0 12px 32px -18px rgba(23,20,29,.35)" }}>
        <div className="flex items-center justify-between border-b rule px-4 py-2.5">
          <span className="mono text-[0.78rem] muted">Approval queue · 1 of 8</span>
          <span className="mono text-[0.78rem]" style={{ color: "var(--s-warn)" }}>Draft</span>
        </div>
        <div className="px-4 py-3 text-[0.9rem] border-b rule grid grid-cols-[4.5rem_1fr] gap-y-1">
          <span className="muted">From</span><span>Maya Chen &lt;maya@brightstudio.example&gt;</span>
          <span className="muted">To</span><span>Raj Patel · Head of Marketing, Acme Robotics</span>
          <span className="muted">Step</span><span>1 of 3 · sends after approval</span>
          <span className="muted">Subject</span><span className="font-semibold">Photos for the Acme launch in March</span>
        </div>
        <div className="px-4 py-4 text-[0.92rem] leading-relaxed">
          <p>Hi Raj,</p>
          <p className="mt-2">Saw that Acme is launching the new picker arm in March. We shoot product launches for hardware teams in LA, usually a one-day studio session plus on-site footage.</p>
          <p className="mt-2">Worth a 20-minute call to see if it fits your launch plan?</p>
          <p className="mt-2">Maya</p>
          <p className="mt-4 pt-3 border-t rule mono text-[0.76rem] muted leading-snug">
            Bright Studio · 123 Main St, Los Angeles, CA 90012<br />Not interested? Unsubscribe: https://…/u/…
          </p>
        </div>
        <div className="flex gap-2 border-t rule px-4 py-3" aria-hidden="true">
          <span className="btn btn-primary" style={{ minHeight: 34, padding: ".35rem .8rem", fontSize: ".85rem" }}>Approve</span>
          <span className="btn btn-quiet" style={{ minHeight: 34, padding: ".35rem .8rem", fontSize: ".85rem" }}>Edit</span>
          <span className="btn btn-quiet" style={{ minHeight: 34, padding: ".35rem .8rem", fontSize: ".85rem" }}>Cancel</span>
        </div>
      </div>
      <figcaption className="mono text-[0.78rem] muted mt-2">The approval queue, with sample data.</figcaption>
    </figure>
  );
}

export default function Home() {
  usePageMeta(null, "Connecttr finds companies that fit what you sell, drafts short email sequences you approve, and sends them from your own Gmail. For B2B service firms.");

  return (
    <PublicLayout>
      {/* Hero */}
      <section aria-labelledby="hero-title" className="wrap pt-14 pb-16 md:pt-20 md:pb-20 grid gap-12 lg:grid-cols-[1.05fr_1fr] items-start">
        <div>
          <p className="eyebrow">Prospecting and outreach for B2B service firms</p>
          <h1 id="hero-title" className="serif mt-4" style={{ fontSize: "clamp(2.2rem, 4.6vw, 3.4rem)", lineHeight: 1.08 }}>
            Find the companies that need your services. Write to them from your own inbox.
          </h1>
          <p className="muted mt-6 max-w-[34rem]" style={{ fontSize: "1.15rem" }}>
            Describe what you sell. Connecttr looks for companies that fit, drafts a short email sequence for each one,
            and waits for your approval before anything goes out. Replies land in your Gmail with an answer already drafted.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/contact?topic=access" className="btn btn-primary">Request access <ArrowRight size={17} aria-hidden="true" /></Link>
            <Link to="/login" className="btn btn-quiet">Sign in</Link>
          </div>
          <p className="mono text-[0.8rem] muted mt-5">
            Invite-only early access · Gmail and Google Workspace mailboxes
          </p>
        </div>
        <ApprovalPreview />
      </section>

      {/* How it works */}
      <section id="how-it-works" aria-labelledby="how-title" className="border-t rule" style={{ background: "var(--s-paper-2)", scrollMarginTop: 16 }}>
        <div className="wrap py-16 md:py-20">
          <h2 id="how-title" className="serif" style={{ fontSize: "clamp(1.7rem, 3vw, 2.3rem)" }}>How it works</h2>
          <p className="muted mt-3 max-w-[40rem]">From a description of your services to a booked meeting, with you deciding at each step.</p>
          <ol className="mt-10 grid gap-x-10 gap-y-8 md:grid-cols-2 lg:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.label} className="border-t pt-4" style={{ borderColor: "var(--s-ink)" }}>
                <p className="mono text-[0.8rem] muted">{String(i + 1).padStart(2, "0")} · {s.label}</p>
                <h3 className="font-semibold mt-1.5 text-[1.1rem]">{s.title}</h3>
                <p className="muted mt-2 text-[0.98rem]">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Safeguards */}
      <section id="safeguards" aria-labelledby="safe-title" className="wrap py-16 md:py-20" style={{ scrollMarginTop: 16 }}>
        <div className="grid gap-10 lg:grid-cols-[1fr_2fr]">
          <div>
            <h2 id="safe-title" className="serif" style={{ fontSize: "clamp(1.7rem, 3vw, 2.3rem)" }}>Outreach you can stand behind</h2>
            <p className="muted mt-3">
              Cold email is regulated, and the rules differ by country. These safeguards are built in;
              deciding who you may lawfully contact is still your call (see the <Link to="/acceptable-use">acceptable use policy</Link>).
            </p>
          </div>
          <dl className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
            {SAFEGUARDS.map(([t, d]) => (
              <div key={t}>
                <dt className="font-semibold">{t}</dt>
                <dd className="muted mt-1 text-[0.98rem]">{d}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {/* Fit */}
      <section aria-labelledby="fit-title" className="border-t rule">
        <div className="wrap py-16 md:py-20">
          <h2 id="fit-title" className="serif" style={{ fontSize: "clamp(1.7rem, 3vw, 2.3rem)" }}>Is it a fit?</h2>
          <div className="mt-8 grid gap-10 md:grid-cols-2">
            <div>
              <h3 className="font-semibold">Built for</h3>
              <ul className="mt-3 space-y-2 muted list-disc pl-5">
                <li>Agencies, studios and consultancies that sell services to other businesses.</li>
                <li>Teams that want a few well-chosen prospects a week, written to individually.</li>
                <li>People who send from Gmail or Google Workspace.</li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold">Not offered yet</h3>
              <ul className="mt-3 space-y-2 muted list-disc pl-5">
                <li>Outlook and Microsoft 365 mailboxes.</li>
                <li>CRM sync. Leads and meetings live in Connecttr for now.</li>
                <li>Phone numbers, LinkedIn automation or bulk sending in the thousands.</li>
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* Next step */}
      <section aria-labelledby="cta-title" className="border-t rule" style={{ background: "var(--s-paper-2)" }}>
        <div className="wrap py-14 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div>
            <h2 id="cta-title" className="serif" style={{ fontSize: "1.7rem" }}>Connecttr is in early access</h2>
            <p className="muted mt-2 max-w-[38rem]">
              Accounts are by invitation while pricing is being set. Tell us what you sell and we'll be in touch.
              Read <Link to="/pricing">what we'll make clear before anyone pays</Link>.
            </p>
          </div>
          <Link to="/contact?topic=access" className="btn btn-primary shrink-0">Request access <ArrowRight size={17} aria-hidden="true" /></Link>
        </div>
      </section>
    </PublicLayout>
  );
}
