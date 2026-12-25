import React, { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import PublicLayout, { usePageMeta } from "./PublicLayout";
import { API_BASE_URL } from "../config";
import { SITE } from "./siteConfig";

const TOPICS = {
  access: "Request early access",
  sales: "Question about plans or a team setup",
  support: "Help with my account",
  privacy: "Privacy request (access, correction, deletion, objection)",
  security: "Report a security issue",
  investor: "Investor or press",
  other: "Something else",
};

// A promise to visitors: change it only if the team can keep it
const REPLY_TIME = "2 business days";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validate(v) {
  const e = {};
  if (!v.name.trim()) e.name = "Enter your name.";
  if (!v.email.trim()) e.email = "Enter your email address.";
  else if (!EMAIL_RE.test(v.email.trim())) e.email = "Enter an email address like name@company.com.";
  if (v.message.trim().length < 10) e.message = "Tell us a little more (at least 10 characters).";
  if (v.message.length > 4000) e.message = "Keep the message under 4,000 characters.";
  return e;
}

export default function Contact() {
  usePageMeta("Contact", "Request early access to Connecttr, ask a question, make a privacy request or report a security issue.");
  const [params] = useSearchParams();
  const initialTopic = TOPICS[params.get("topic")] ? params.get("topic") : "access";
  const [v, setV] = useState({ topic: initialTopic, name: "", email: "", company: "", company_url: "", message: "", website: "" });
  const [errors, setErrors] = useState({});
  const [state, setState] = useState("idle"); // idle | sending | sent | failed
  const [failure, setFailure] = useState("");
  const refs = { name: useRef(null), email: useRef(null), message: useRef(null) };
  const summaryRef = useRef(null);

  // "Request access" in the header can be pressed while already here
  const asked = params.get("topic");
  useEffect(() => { if (TOPICS[asked]) setV(s => ({ ...s, topic: asked })); }, [asked]);

  const set = (k) => (e) => setV(s => ({ ...s, [k]: e.target.value }));

  const aboutCompany = v.topic === "access" || v.topic === "sales";

  const submit = async (e) => {
    e.preventDefault();
    const found = validate(v);
    setErrors(found);
    const first = ["name", "email", "message"].find(k => found[k]);
    if (first) { refs[first].current?.focus(); return; }
    setState("sending"); setFailure("");
    try {
      const r = await fetch(`${API_BASE_URL}/public/contact`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...v, name: v.name.trim(), email: v.email.trim(), company: v.company.trim(), company_url: aboutCompany ? v.company_url.trim() : "", message: v.message.trim() }),
      });
      if (r.ok) { setState("sent"); return; }
      setFailure(r.status === 429
        ? "Too many messages from this connection. Please try again in an hour."
        : r.status === 422 ? "Some details weren't accepted. Check the fields and try again."
        : "We couldn't send your message just now. Please try again in a few minutes.");
      setState("failed");
    } catch {
      setFailure("We couldn't reach the server. Check your connection and try again.");
      setState("failed");
    }
    setTimeout(() => summaryRef.current?.focus(), 0);
  };

  const fieldProps = (k) => ({
    id: `c-${k}`, value: v[k], onChange: set(k), "aria-invalid": errors[k] ? "true" : undefined,
    "aria-describedby": errors[k] ? `c-${k}-err` : undefined,
  });

  return (
    <PublicLayout>
      <div className="prose-wrap pt-14">
        <p className="eyebrow">Contact</p>
        <h1 className="serif mt-3" style={{ fontSize: "clamp(2rem, 4vw, 2.8rem)", lineHeight: 1.1 }}>Get in touch</h1>
        <p className="muted mt-4">
          For early access, tell us what you sell and who you'd like to reach. Privacy and security reports go to the same team;
          pick the topic so they're handled first.
          {SITE.contactEmail && <> You can also email <a href={`mailto:${SITE.contactEmail}`}>{SITE.contactEmail}</a>.</>}
        </p>

        {state === "sent" ? (
          <div role="status" className="mt-10 border rule p-6" style={{ borderRadius: 8 }}>
            <p className="flex items-center gap-2 font-semibold" style={{ color: "var(--s-ok)" }}>
              <CheckCircle2 size={20} aria-hidden="true" /> Message received
            </p>
            <p className="mt-2">Thanks, {v.name.split(" ")[0]}. We'll reply to {v.email} within {REPLY_TIME}. Nothing else is done with these details.</p>
            <p className="mt-4"><Link to="/">Back to the home page</Link></p>
          </div>
        ) : (
          <form onSubmit={submit} noValidate className="mt-10 grid gap-6" aria-describedby="c-note">
            {state === "failed" && (
              <div ref={summaryRef} tabIndex={-1} role="alert" className="border-2 p-4" style={{ borderColor: "#b3261e", borderRadius: 6 }}>
                {failure}
              </div>
            )}
            <div>
              <label htmlFor="c-topic" className="block font-semibold mb-1.5">Topic</label>
              <select {...fieldProps("topic")}>
                {Object.entries(TOPICS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
            </div>
            <div className="grid sm:grid-cols-2 gap-6">
              <div>
                <label htmlFor="c-name" className="block font-semibold mb-1.5">Name</label>
                <input ref={refs.name} type="text" autoComplete="name" maxLength={100} required {...fieldProps("name")} />
                {errors.name && <p id="c-name-err" className="field-error">{errors.name}</p>}
              </div>
              <div>
                <label htmlFor="c-email" className="block font-semibold mb-1.5">Work email</label>
                <input ref={refs.email} type="email" autoComplete="email" maxLength={254} required {...fieldProps("email")} />
                {errors.email && <p id="c-email-err" className="field-error">{errors.email}</p>}
              </div>
            </div>
            <div>
              <label htmlFor="c-company" className="block font-semibold mb-1.5">Company <span className="muted font-normal">(optional)</span></label>
              <input type="text" autoComplete="organization" maxLength={150} {...fieldProps("company")} />
            </div>
            {aboutCompany && (
              <div>
                <label htmlFor="c-company_url" className="block font-semibold mb-1.5">Company website <span className="muted font-normal">(optional)</span></label>
                <input type="text" inputMode="url" autoComplete="url" maxLength={200} {...fieldProps("company_url")} />
              </div>
            )}
            <div>
              <label htmlFor="c-message" className="block font-semibold mb-1.5">Message</label>
              <textarea ref={refs.message} maxLength={4000} required {...fieldProps("message")} />
              {errors.message && <p id="c-message-err" className="field-error">{errors.message}</p>}
            </div>
            {/* Spam trap: hidden from people and screen readers, filled by bots */}
            <div aria-hidden="true" style={{ position: "absolute", left: "-10000px", width: 1, height: 1, overflow: "hidden" }}>
              <label htmlFor="c-website">Website</label>
              <input id="c-website" type="text" tabIndex={-1} autoComplete="off" value={v.website} onChange={set("website")} />
            </div>
            <p id="c-note" className="muted text-[0.92rem]">
              We reply within {REPLY_TIME}. We use these details only to reply, and delete them after 12 months. See the <Link to="/privacy">privacy policy</Link>.
            </p>
            <div>
              <button type="submit" className="btn btn-primary" disabled={state === "sending"}>
                {state === "sending" ? "Sending…" : "Send message"}
              </button>
            </div>
          </form>
        )}
      </div>
    </PublicLayout>
  );
}
