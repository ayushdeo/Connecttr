import React, { useEffect, useState } from "react";
import { Loader2, Plus, Trash2, Copy, Check, Ban } from "lucide-react";
import api from "../utils/api";
import { useAuth } from "../context/AuthContext";
import { errMsg } from "./Outreach";

// Settings -> Outreach: who sends, the postal address and opt-out every cold
// email needs, the booking link reply drafts offer, and the do-not-contact list.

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

  useEffect(() => {
    api.get("/outreach/settings").then(r => setForm({ ...r.data, senders: r.data.senders?.length ? r.data.senders : [] }))
      .catch(e => setMsg(errMsg(e, "Could not load outreach settings")));
    api.get("/outreach/suppressions").then(r => setBlocked(r.data)).catch(() => {});
  }, []);

  if (!form) return <div className="py-8 text-center"><Loader2 className="animate-spin mx-auto text-royal-amethyst" /></div>;

  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const setSender = (i, k, v) => set("senders", form.senders.map((s, j) => (j === i ? { ...s, [k]: v } : s)));

  const save = async () => {
    setSaving(true); setMsg("");
    try {
      const r = await api.put("/outreach/settings", {
        company_name: form.company_name, postal_address: form.postal_address, signature: form.signature,
        booking_url: form.booking_url || "", senders: form.senders.filter(s => s.email?.trim()),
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
      {!canEdit && <p className="text-xs text-soft-violet">Only owners and admins can change these.</p>}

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
          <p className="text-[11px] text-soft-violet/70">The address must be on a domain verified with your email provider, or sends will be refused.</p>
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
