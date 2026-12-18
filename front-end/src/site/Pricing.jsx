import React from "react";
import { Link } from "react-router-dom";
import PublicLayout, { usePageMeta } from "./PublicLayout";

// No prices are shown until they are approved. When they are, each plan must
// state everything in WILL_STATE before checkout (docs/14-launch-readiness.md).

const WILL_STATE = [
  ["Price and billing interval", "Monthly or yearly, the currency, and whether tax is included."],
  ["What's included", "Connected mailboxes, leads discovered, emails sent and AI drafts per month, and team seats."],
  ["What happens at a limit", "Whether work pauses or extra usage is charged, and at what rate. Nothing is charged without a stated rate."],
  ["Trials", "How long, what's included, and whether a card is needed. A trial never turns into a paid plan without notice."],
  ["Renewal and cancellation", "When renewal happens, how to cancel in the app, and what happens to your data after cancelling."],
  ["Restrictions", "Countries or uses we can't support, and the acceptable use rules that apply to every plan."],
];

export default function Pricing() {
  usePageMeta("Pricing", "Connecttr is in invite-only early access. Pricing has not been set; early access accounts are not charged.");
  return (
    <PublicLayout>
      <div className="prose-wrap pt-14 pb-4">
        <p className="eyebrow">Pricing</p>
        <h1 className="serif mt-3" style={{ fontSize: "clamp(2rem, 4vw, 2.8rem)", lineHeight: 1.1 }}>
          Pricing isn't set yet
        </h1>
        <p className="mt-5" style={{ fontSize: "1.12rem" }}>
          Connecttr is in invite-only early access. Early access accounts are not charged, and we don't collect payment details.
          If you'd like to try it, <Link to="/contact?topic=access">request access</Link> and tell us what you sell.
        </p>
        <p className="muted mt-4">
          Running costs depend mostly on how many companies are searched and how many drafts are written, so plans will
          likely be based on those. Before anyone is asked to pay, each plan will say:
        </p>
        <dl className="mt-8 divide-y" style={{ borderTop: "1px solid var(--s-rule)", borderBottom: "1px solid var(--s-rule)" }}>
          {WILL_STATE.map(([t, d]) => (
            <div key={t} className="py-4 grid sm:grid-cols-[13rem_1fr] gap-1 sm:gap-6" style={{ borderColor: "var(--s-rule)" }}>
              <dt className="font-semibold">{t}</dt>
              <dd className="muted">{d}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-8">
          Questions about a team or agency setup? <Link to="/contact?topic=sales">Contact us</Link>.
        </p>
      </div>
    </PublicLayout>
  );
}
