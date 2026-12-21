import React, { useEffect, useState } from "react";
import { Loader2, Plus, Trash2, Copy, Check, Ban, Mail, AlertTriangle } from "lucide-react";
import api from "../utils/api";
import { API_BASE_URL } from "../config";
import { useAuth } from "../context/AuthContext";
import { errMsg } from "./Outreach";

// Settings -> Outreach: who sends, the postal address and opt-out every cold
// email needs, the booking link reply drafts offer, and the do-not-contact list.

const CONNECT_RESULT = {
  connected: "Gmail connected. Sequences and Email Hub now send from it.",
  cancelled: "Gmail connection cancelled.",
  expired: "That connection link expired. Try again.",
  missing_scope: "Google didn't grant permission to send. Connect again and tick \"Send email on your behalf\".",
  no_refresh_token: "Google didn't return offline access. Remove Connecttr at myaccount.google.com/permissions and connect again.",
  failed: "Could not connect Gmail. Try again.",
  not_configured: "Gmail sending isn't set up on the server yet (Google OAuth client and MAILBOX_TOKEN_KEY). See docs/13-aws-deployment.md.",
};

const input = "w-full bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist outline-none focus:border-royal-amethyst disabled:opacity-60";
const labelCls = "block text-xs font-bold text-soft-violet uppercase tracking-widest mb-1.5";

export default function OutreachSettings() {
  const { user } = useAuth();
  const canEdit = ["owner", "admin"].includes(user?.role);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");
  const [hook, setHook] = useState(null);
  const [copied, setCopied] = useState("");
  const [blocked, setBlocked] = useState([]);
  const [blockEmail, setBlockEmail] = useState("");
  const [mailboxes, setMailboxes] = useState([]);
  const [connecting, setConnecting] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    api.get("/mailboxes").then(r => setMailboxes(r.data)).catch(() => {});
    const result = new URLSearchParams(window.location.search).get("mailbox");
    if (result && CONNECT_RESULT[result]) {
      setNotice(CONNECT_RESULT[result]);
      window.history.replaceState(null, "", window.location.pathname);
    }
    api.get("/outreach/settings").then(r => setForm({ ...r.data, senders: r.data.senders?.length ? r.data.senders : [] }))
      .catch(e => setMsg(errMsg(e, "Could not load outreach settings")));
    api.get("/outreach/suppressions").then(r => setBlocked(r.data)).catch(() => {});
  }, []);

  if (!form) return <div className="py-8 text-center"><Loader2 className="animate-spin mx-auto text-royal-amethyst" /></div>;

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const setSender = (i, k, v) => set("senders", form.senders.map((s, j) => (j === i ? { ...s, [k]: v } : s)));

  const setRule = async (k, value) => {
    setMsg("");
    try {
      const r = await api.put("/outreach/settings", { [k]: value });
      // only the rules: the rest of the form may hold edits that aren't saved yet
      const { outreach_ack_at, track_engagement, source_notice } = r.data;
      setForm(f => ({ ...f, outreach_ack_at, track_engagement, source_notice }));
    } catch (e) {
      setMsg(errMsg(e, "Could not save"));
    }
  };

  const save = async () => {
    setSaving(true); setMsg("");
    try {
      const r = await api.put("/outreach/settings", {
        company_name: form.company_name, postal_address: form.postal_address, signature: form.signature,
        booking_url: form.booking_url || "", privacy_url: form.privacy_url || "", senders: form.senders.filter(s => s.email?.trim()),
      });
      setForm(f => ({ ...f, ...r.data }));
      setMsg("Saved.");
    } catch (e) {
      setMsg(errMsg(e, "Could not save"));
    } finally {
      setSaving(false);
    }
  };

  const makeHook = async () => {
    try {
      const r = await api.post("/outreach/settings/booking-webhook");
      setHook(r.data);
      set("booking_webhook_url", r.data.url);
    } catch (e) {
      setMsg(errMsg(e));
    }
  };

  const copy = (text, key) => {
    navigator.clipboard?.writeText(text);
    setCopied(key); setTimeout(() => setCopied(""), 1500);
  };

  const connectGmail = async () => {
    setConnecting(true);
    try {
      await api.get("/mailboxes"); // refreshes the session cookie if needed before leaving for Google
      window.location.href = `${API_BASE_URL}/mailboxes/google/connect`;
    } catch (e) {
      setConnecting(false);
      setMsg(errMsg(e, "Could not start the Gmail connection"));
    }
  };

  const disconnect = async (m) => {
    if (!window.confirm(`Disconnect ${m.email}? Scheduled emails from it will wait until it is connected again.`)) return;
    try {
      await api.delete(`/mailboxes/${m.id}`);
      setMailboxes(list => list.filter(x => x.id !== m.id));
      set("senders", form.senders.filter(s => s.email?.toLowerCase() !== m.email));
    } catch (e) {
      setMsg(errMsg(e));
    }
  };

  const block = async () => {
    try {
      await api.post("/outreach/suppressions", { email: blockEmail });
      setBlockEmail("");
      setBlocked((await api.get("/outreach/suppressions")).data);
    } catch (e) {
      setMsg(errMsg(e));
    }
  };

  return (
    <div className="p-5 space-y-6">
      {notice && (
        <div role="status" className="text-sm text-mist bg-royal-amethyst/15 border border-royal-amethyst/30 rounded-lg px-3 py-2">{notice}</div>
      )}
      {!canEdit && <p className="text-xs text-soft-violet">Only owners and admins can change these.</p>}

      <fieldset className="border border-overlay/10 rounded-lg p-4 space-y-4">
        <legend className={labelCls + " px-1"}>Outreach rules</legend>
        <div className="flex items-start gap-3">
          <input id="os-ack" type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-royal-amethyst" disabled={!canEdit}
            checked={!!form.outreach_ack_at} onChange={e => setRule("accept_outreach_rules", e.target.checked)}
            aria-describedby="os-ack-help" />
          <div>
            <label htmlFor="os-ack" className="text-sm text-mist font-semibold">
              We accept the <a href="/acceptable-use" target="_blank" rel="noreferrer" className="underline">acceptable use policy</a> for outreach
            </label>
            <p id="os-ack-help" className="text-xs text-soft-violet mt-1 leading-relaxed">
              You confirm that you'll only email people at work about something relevant to their role, that you have a lawful
              basis to contact them where they are (some countries, such as Canada and Germany, generally need prior consent
              even for business email), and that you'll honour every opt-out. Cold email stays locked until this is accepted.
              {form.outreach_ack_at && <> Accepted {new Date(form.outreach_ack_at).toLocaleDateString()}.</>}
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <input id="os-track" type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-royal-amethyst" disabled={!canEdit}
            checked={!!form.track_engagement} onChange={e => setRule("track_engagement", e.target.checked)}
            aria-describedby="os-track-help" />
          <div>
            <label htmlFor="os-track" className="text-sm text-mist font-semibold">Track opens and clicks</label>
            <p id="os-track-help" className="text-xs text-soft-violet mt-1 leading-relaxed">
              Off by default. When on, emails sent through Postmark include a tracking image and tracked links; opens are
              unreliable and tracking is personal data, so mention it in your own privacy notice. Emails sent from a
              connected Gmail mailbox are never tracked.
            </p>
          </div>
        </div>
        <div className="flex items-start gap-3">
          <input id="os-source" type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-royal-amethyst" disabled={!canEdit}
            checked={form.source_notice !== false} onChange={e => setRule("source_notice", e.target.checked)}
            aria-describedby="os-source-help" />
          <div className="flex-1">
            <label htmlFor="os-source" className="text-sm text-mist font-semibold">Say where we found their address</label>
            <p id="os-source-help" className="text-xs text-soft-violet mt-1 leading-relaxed">
              Adds one line to the footer of cold emails, for example “We found your work address on acme.com.” EU and UK law
              (GDPR Article 14) requires telling people this, along with a fuller privacy notice. Keep it on if you email anyone there.
            </p>
            <label className={labelCls + " mt-3"} htmlFor="os-privacy">Link to your privacy notice (optional)</label>
            <input id="os-privacy" type="url" className={input} disabled={!canEdit} value={form.privacy_url || ""}
              onChange={e => set("privacy_url", e.target.value)} placeholder="https://yourdomain.com/privacy" />
          </div>
        </div>
      </fieldset>

      <div className="grid sm:grid-cols-2 gap-4">
        <div>
          <label className={labelCls} htmlFor="os-company">Company name</label>
          <input id="os-company" className={input} disabled={!canEdit} value={form.company_name || ""}
            onChange={e => set("company_name", e.target.value)} placeholder="Bright Studio LLC" />
        </div>
        <div>
          <label className={labelCls} htmlFor="os-address">Postal address</label>
          <input id="os-address" className={input} disabled={!canEdit} value={form.postal_address || ""}
            onChange={e => set("postal_address", e.target.value)} placeholder="123 Main St, Los Angeles, CA 90012" />
          <p className="text-[11px] text-soft-violet/70 mt-1">Required by law in every cold email (CAN-SPAM). Goes in the footer with the unsubscribe link.</p>
        </div>
      </div>

      <div>
        <span className={labelCls}>Gmail mailboxes</span>
        <div className="space-y-2">
          {mailboxes.map(m => (
            <div key={m.id} className="flex items-center gap-3 bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2">
              <Mail size={16} className="text-royal-amethyst shrink-0" />
              <div className="min-w-0 flex-1">
                <div className="text-sm text-mist truncate">{m.name ? `${m.name} · ` : ""}{m.email}</div>
                {m.status === "reconnect"
                  ? <div className="text-[11px] text-rose-600 dark:text-rose-300 flex items-center gap-1"><AlertTriangle size={12} /> Google access expired. Sends from it are on hold.</div>
                  : <div className="text-[11px] text-soft-violet/70">Connected{m.connected_at ? ` ${new Date(m.connected_at).toLocaleDateString()}` : ""}</div>}
              </div>
              {canEdit && m.status === "reconnect" && (
                <button onClick={connectGmail} className="text-xs font-semibold text-royal-amethyst hover:underline">Reconnect</button>
              )}
              {canEdit && (
                <button onClick={() => disconnect(m)} aria-label={`Disconnect ${m.email}`}
                  className="p-1.5 text-soft-violet hover:text-rose-300"><Trash2 size={15} /></button>
              )}
            </div>
          ))}
          <button onClick={connectGmail} disabled={connecting}
            className="flex items-center gap-2 text-sm font-semibold px-3 py-2 rounded-lg bg-royal-amethyst text-white hover:opacity-90 disabled:opacity-60">
            {connecting ? <Loader2 size={14} className="animate-spin" /> : <Mail size={14} />}
            Connect Gmail or Google Workspace
          </button>
          <p className="text-[11px] text-soft-violet/70">
            Emails go out from your own mailbox, show in its Sent folder, and replies come back to it. Connecttr checks those threads every few minutes for replies.
            Keep cold volume low per mailbox (the daily cap applies to each).
          </p>
        </div>
      </div>

      <div>
        <span className={labelCls}>Send from</span>
        <div className="space-y-2">
          {form.senders.map((s, i) => (
            <div key={i} className="flex gap-2">
              <input className={input} disabled={!canEdit} value={s.name || ""} placeholder="Name"
                onChange={e => setSender(i, "name", e.target.value)} aria-label="Sender name" />
              <input className={input} disabled={!canEdit} value={s.email || ""} placeholder="you@yourdomain.com"
                onChange={e => setSender(i, "email", e.target.value)} aria-label="Sender email" />
              {canEdit && (
                <button onClick={() => set("senders", form.senders.filter((_, j) => j !== i))} aria-label="Remove sender"
                  className="p-2 text-soft-violet hover:text-rose-300"><Trash2 size={16} /></button>
              )}
            </div>
          ))}
          {canEdit && (
            <button onClick={() => set("senders", [...form.senders, { name: "", email: "" }])}
              className="flex items-center gap-1.5 text-sm text-royal-amethyst font-semibold hover:underline">
              <Plus size={14} /> Add sender
            </button>
          )}
          <p className="text-[11px] text-soft-violet/70">Connected mailboxes are added here automatically. Any other address is only sent through Email Hub's provider (Postmark), which needs that domain verified.</p>
        </div>
      </div>

      <div>
        <label className={labelCls} htmlFor="os-signature">Signature</label>
        <textarea id="os-signature" rows={3} className={input} disabled={!canEdit} value={form.signature || ""}
          onChange={e => set("signature", e.target.value)} placeholder={"Maya Chen\nBright Studio"} />
      </div>

      <div>
        <label className={labelCls} htmlFor="os-booking">Booking link</label>
        <input id="os-booking" className={input} disabled={!canEdit} value={form.booking_url || ""}
          onChange={e => set("booking_url", e.target.value)} placeholder="https://cal.com/you/intro" />
        <p className="text-[11px] text-soft-violet/70 mt-1">AI answers to interested replies offer this link.</p>
        {canEdit && (
          <div className="mt-3 p-3 rounded-lg bg-overlay/5 border border-overlay/10 text-xs space-y-2">
            <div className="text-soft-violet">
              To record Cal.com bookings automatically, add a webhook in Cal.com (Settings → Developer → Webhooks)
              for "Booking created", "rescheduled" and "cancelled".
            </div>
            {form.booking_webhook_url ? (
              <CopyRow label="Webhook URL" value={form.booking_webhook_url} copied={copied === "url"} onCopy={() => copy(form.booking_webhook_url, "url")} />
            ) : (
              <button onClick={makeHook} className="text-royal-amethyst font-semibold hover:underline">Create webhook URL and secret</button>
            )}
            {hook?.secret && (
              <>
                <CopyRow label="Secret" value={hook.secret} copied={copied === "secret"} onCopy={() => copy(hook.secret, "secret")} />
                <div className="text-mist font-semibold">Paste the secret into Cal.com now. It won't be shown again.</div>
              </>
            )}
          </div>
        )}
      </div>

      {canEdit && (
        <div className="flex items-center gap-3">
          <button onClick={save} disabled={saving}
            className="px-5 py-2 rounded-lg bg-royal-amethyst text-white text-sm font-semibold disabled:opacity-50 flex items-center gap-2">
            {saving && <Loader2 size={14} className="animate-spin" />} Save outreach settings
          </button>
          {msg && <span className="text-sm text-lilac-mist">{msg}</span>}
        </div>
      )}

      <div className="pt-4 border-t border-overlay/5">
        <span className={labelCls}>Do not contact ({blocked.length})</span>
        <p className="text-[11px] text-soft-violet/70 mb-2">Unsubscribes, spam complaints and blocked addresses. Nobody on this list can be emailed again.</p>
        <div className="flex gap-2 mb-3">
          <input className={input} value={blockEmail} onChange={e => setBlockEmail(e.target.value)} placeholder="someone@company.com" aria-label="Address to block" />
          <button onClick={block} disabled={!blockEmail.includes("@")}
            className="px-4 rounded-lg border border-overlay/10 text-sm text-soft-violet hover:text-rose-300 disabled:opacity-40 flex items-center gap-1.5">
            <Ban size={14} /> Block
          </button>
        </div>
        <div className="max-h-48 overflow-y-auto custom-scrollbar divide-y divide-overlay/5 text-sm">
          {blocked.map(b => (
            <div key={b.email} className="flex justify-between py-1.5">
              <span className="text-mist">{b.email}</span>
              <span className="text-xs text-soft-violet">{b.reason.replace("_", " ")}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function CopyRow({ label, value, copied, onCopy }) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-soft-violet w-24 shrink-0">{label}</span>
      <code className="flex-1 truncate bg-midnight-plum px-2 py-1 rounded text-mist">{value}</code>
      <button onClick={onCopy} aria-label={`Copy ${label}`} className="text-soft-violet hover:text-mist">
        {copied ? <Check size={14} className="text-emerald-400" /> : <Copy size={14} />}
      </button>
    </div>
  );
}
