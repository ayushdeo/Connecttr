import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Send, Sparkles, Loader2, Check, X, ChevronDown, ChevronRight, AlertTriangle, Clock, Pencil, Users,
} from "lucide-react";
import api from "../utils/api";

// Approval queue (Phase 3). The API only writes drafts; nothing is sent until a
// person approves it, and then the outreach engine sends each step when it's due.

const STATUS = {
  draft:        { label: "Draft",        cls: "bg-overlay/5 text-soft-violet border-overlay/10" },
  approved:     { label: "Scheduled",    cls: "bg-royal-amethyst/15 text-lilac-mist border-royal-amethyst/30" },
  sending:      { label: "Sending",      cls: "bg-amber-500/10 text-amber-400 border-amber-500/20" },
  sent:         { label: "Sent",         cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" },
  needs_review: { label: "Needs review", cls: "bg-amber-500/10 text-amber-400 border-amber-500/20" },
  failed:       { label: "Failed",       cls: "bg-rose-500/10 text-rose-400 border-rose-500/20" },
  cancelled:    { label: "Cancelled",    cls: "bg-overlay/5 text-mist/40 border-overlay/5" },
};
const FILTERS = ["draft", "approved", "sent", "needs_review", "failed", "cancelled"];
const BATCH = 5;

export const errMsg = (e, fallback = "Something went wrong") => {
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return d[0].msg;
  return fallback;
};

const fmtTime = (iso) => {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

export default function Outreach({ onNavigate }) {
  const [campaigns, setCampaigns] = useState([]);
  const [campaignId, setCampaignId] = useState(() => localStorage.getItem("connecttr.outreachCampaign") || "");
  const [settings, setSettings] = useState(null);
  const [tab, setTab] = useState("queue");
  const [error, setError] = useState("");
  const [org, setOrg] = useState(null);

  useEffect(() => {
    api.get("/campaigns").then(r => {
      setCampaigns(r.data);
      if (!r.data.find(c => c.id === campaignId) && r.data[0]) setCampaignId(r.data[0].id);
    }).catch(() => setError("Could not load campaigns"));
    api.get("/outreach/settings").then(r => setSettings(r.data)).catch(() => {});
    api.get("/orgs/status").then(r => setOrg(r.data)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { if (campaignId) localStorage.setItem("connecttr.outreachCampaign", campaignId); }, [campaignId]);

  const missing = settings && [
    !settings.senders?.length && "a sender address",
    !settings.postal_address?.trim() && "your postal address",
    !settings.outreach_ack_at && "an admin's acceptance of the outreach rules",
  ].filter(Boolean);

  return (
    <div className="flex flex-col p-8 gap-6 min-h-screen text-mist font-sans max-w-6xl mx-auto w-full">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-mist mb-2">Outreach</h1>
          <p className="text-soft-violet">Write sequences, check them, approve them. Nothing sends until you approve it.</p>
        </div>
        <select
          className="bg-midnight-plum text-mist border border-overlay/10 rounded-lg px-4 py-2 text-sm font-semibold outline-none focus:border-royal-amethyst/60"
          value={campaignId} onChange={e => setCampaignId(e.target.value)} aria-label="Campaign">
          {campaigns.length === 0 && <option value="">No campaigns yet</option>}
          {campaigns.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </div>

      {(org?.sending_paused || org?.delete_after) && (
        <div className="flex items-start gap-3 p-4 rounded-xl border border-rose-500/30 bg-rose-500/10 text-sm">
          <AlertTriangle size={18} className="text-rose-600 dark:text-rose-300 shrink-0 mt-0.5" />
          <div className="flex-1">
            {org.delete_after
              ? <>This organization is scheduled for deletion on {new Date(org.delete_after).toLocaleDateString()}, so cold email is off.</>
              : <><strong>Cold email is paused.</strong> {org.sending_paused.reason} Approved emails wait until an owner or admin resumes it on the Organization page.</>}
          </div>
        </div>
      )}
      {missing?.length > 0 && (
        <div className="flex items-start gap-3 p-4 rounded-xl border border-amber-500/30 bg-amber-500/10 text-sm">
          <AlertTriangle size={18} className="text-amber-400 shrink-0 mt-0.5" />
          <div className="flex-1">
            Before emails can go out, Settings → Outreach needs {missing.join(", ")}. Every cold email carries your postal address and an unsubscribe link.
          </div>
          <button onClick={() => onNavigate?.("settings")} className="text-royal-amethyst font-semibold hover:underline whitespace-nowrap">
            Open settings
          </button>
        </div>
      )}
      {error && <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-300 text-sm">{error}</div>}

      <div className="flex gap-1 p-1 bg-midnight-plum/40 rounded-xl border border-overlay/5 w-fit">
        {[["queue", "Approval queue"], ["add", "Add leads"]].map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${tab === k ? "bg-royal-amethyst text-white shadow" : "text-soft-violet hover:text-mist"}`}>
            {label}
          </button>
        ))}
      </div>

      {!campaignId ? (
        <Empty text="Create a campaign and find leads first; they show up here." />
      ) : tab === "queue" ? (
        <Queue campaignId={campaignId} onAdd={() => setTab("add")} />
      ) : (
        <AddLeads campaignId={campaignId} settings={settings} onDone={() => setTab("queue")} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------- queue

function Queue({ campaignId, onAdd }) {
  const [data, setData] = useState({ messages: [], counts: {} });
  const [filter, setFilter] = useState("draft");
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.get(`/sequences/queue?campaign_id=${encodeURIComponent(campaignId)}`);
      setData(r.data);
    } catch (e) {
      setNote(errMsg(e, "Could not load the queue"));
    } finally {
      setLoading(false);
    }
  }, [campaignId]);

  useEffect(() => { load(); setSelected(new Set()); }, [load]);

  // one card per lead, holding the steps that match the filter
  const groups = useMemo(() => {
    const by = new Map();
    data.messages.filter(m => m.status === filter || (filter === "approved" && m.status === "sending")).forEach(m => {
      if (!by.has(m.lead_id)) by.set(m.lead_id, { lead_id: m.lead_id, name: m.lead_name, company: m.lead_company, email: m.to_email, steps: [] });
      by.get(m.lead_id).steps.push(m);
    });
    return [...by.values()];
  }, [data, filter]);

  const selectable = filter === "draft" || filter === "approved";
  const toggle = (ids) => setSelected(prev => {
    const next = new Set(prev);
    const all = ids.every(id => next.has(id));
    ids.forEach(id => (all ? next.delete(id) : next.add(id)));
    return next;
  });
  const allIds = groups.flatMap(g => g.steps.map(s => s.id));

  const act = async (path, verb) => {
    if (!selected.size) return;
    setBusy(true); setNote("");
    try {
      const r = await api.post(path, { message_ids: [...selected] });
      const d = r.data;
      setNote(verb === "approve"
        ? `${d.approved} approved${d.skipped ? `, ${d.skipped} skipped (lead opted out or was stopped)` : ""}. Step 1 goes out on the engine's next run.`
        : `${d.cancelled} cancelled.`);
      setSelected(new Set());
      await load();
    } catch (e) {
      setNote(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {FILTERS.map(f => (
          <button key={f} onClick={() => { setFilter(f); setSelected(new Set()); }}
            className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-all
              ${filter === f ? "bg-royal-amethyst text-white border-royal-amethyst" : "border-overlay/10 text-soft-violet hover:text-mist"}`}>
            {STATUS[f].label} <span className="opacity-70">{(data.counts[f] || 0) + (f === "approved" ? (data.counts.sending || 0) : 0)}</span>
          </button>
        ))}
      </div>

      {selectable && groups.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 p-3 rounded-xl bg-slate/60 border border-overlay/5 theme-surface sticky top-2 z-10">
          <label className="flex items-center gap-2 text-sm text-soft-violet cursor-pointer">
            <input type="checkbox" className="accent-royal-amethyst"
              checked={allIds.length > 0 && allIds.every(id => selected.has(id))} onChange={() => toggle(allIds)} />
            Select all
          </label>
          <span className="text-xs text-soft-violet/70">{selected.size} selected</span>
          <div className="flex-1" />
          {filter === "draft" && (
            <button disabled={!selected.size || busy} onClick={() => act("/sequences/approve", "approve")}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-royal-amethyst text-white text-sm font-semibold disabled:opacity-40">
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Approve
            </button>
          )}
          <button disabled={!selected.size || busy} onClick={() => act("/sequences/cancel", "cancel")}
            className="flex items-center gap-2 px-4 py-2 rounded-lg border border-overlay/10 text-sm text-soft-violet hover:text-rose-300 disabled:opacity-40">
            <X size={14} /> Cancel
          </button>
        </div>
      )}
      {note && <div className="text-sm text-lilac-mist">{note}</div>}

      {loading ? (
        <div className="py-16 text-center text-soft-violet"><Loader2 className="animate-spin mx-auto text-royal-amethyst" /></div>
      ) : groups.length === 0 ? (
        <Empty text={filter === "draft" ? "No drafts waiting. Add leads to write sequences for them." : `Nothing ${STATUS[filter].label.toLowerCase()}.`}
          action={filter === "draft" ? <button onClick={onAdd} className="mt-3 text-royal-amethyst font-semibold hover:underline">Add leads</button> : null} />
      ) : (
        <div className="space-y-3">
          {groups.map(g => (
            <LeadGroup key={g.lead_id} group={g} selectable={selectable} selected={selected} toggle={toggle} onSaved={load} />
          ))}
        </div>
      )}
    </div>
  );
}

function LeadGroup({ group, selectable, selected, toggle, onSaved }) {
  const [open, setOpen] = useState(group.steps.length <= 3 && group.steps[0]?.status === "draft");
  const ids = group.steps.map(s => s.id);
  return (
    <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 shadow-lg overflow-hidden">
      <div className="flex items-center gap-3 p-4">
        {selectable && (
          <input type="checkbox" className="accent-royal-amethyst" aria-label={`Select ${group.name || group.email}`}
            checked={ids.every(id => selected.has(id))} onChange={() => toggle(ids)} />
        )}
        <button onClick={() => setOpen(o => !o)} className="flex-1 flex items-center gap-3 text-left min-w-0">
          {open ? <ChevronDown size={16} className="text-soft-violet" /> : <ChevronRight size={16} className="text-soft-violet" />}
          <div className="min-w-0">
            <div className="font-semibold text-mist truncate">{group.name || group.email}</div>
            <div className="text-xs text-soft-violet truncate">{[group.company, group.email].filter(Boolean).join(" · ")}</div>
          </div>
        </button>
        <div className="flex gap-1">
          {group.steps.map(s => (
            <span key={s.id} className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold ${STATUS[s.status]?.cls}`}>
              {s.step}
            </span>
          ))}
        </div>
      </div>
      {open && (
        <div className="border-t border-overlay/5 divide-y divide-overlay/5">
          {group.steps.map(s => <StepRow key={s.id} msg={s} onSaved={onSaved} />)}
        </div>
      )}
    </div>
  );
}

function StepRow({ msg, onSaved }) {
  const editable = msg.status === "draft" || msg.status === "approved";
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ subject: msg.subject, body: msg.body, delay_days: msg.delay_days });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  const save = async () => {
    setSaving(true); setErr("");
    try {
      await api.patch(`/sequences/messages/${msg.id}`, {
        subject: form.subject, body: form.body, ...(msg.step > 1 ? { delay_days: Number(form.delay_days) } : {}),
      });
      setEditing(false);
      onSaved();
    } catch (e) {
      setErr(errMsg(e, "Could not save"));
    } finally {
      setSaving(false);
    }
  };

  const when = msg.status === "sent" ? `Sent ${fmtTime(msg.sent_at) || ""}`
    : msg.status === "approved" ? (msg.send_after ? `Sends ${fmtTime(msg.send_after)}` : `Sends ${msg.delay_days} days after step ${msg.step - 1}`)
    : msg.step === 1 ? "Sends when approved" : `${msg.delay_days} days after step ${msg.step - 1}`;

  return (
    <div className="p-4 pl-12">
      <div className="flex items-center gap-3 mb-2 text-xs">
        <span className="font-bold text-soft-violet uppercase tracking-wider">Step {msg.step}</span>
        <span className={`px-2 py-0.5 rounded-full border font-semibold ${STATUS[msg.status]?.cls}`}>{STATUS[msg.status]?.label}</span>
        <span className="flex items-center gap-1 text-soft-violet/80"><Clock size={11} /> {when}</span>
        {msg.source === "ai" && <span className="flex items-center gap-1 text-soft-violet/60"><Sparkles size={11} /> AI draft</span>}
        <div className="flex-1" />
        {editable && !editing && (
          <button onClick={() => setEditing(true)} className="flex items-center gap-1 text-soft-violet hover:text-mist">
            <Pencil size={12} /> Edit
          </button>
        )}
      </div>
      {editing ? (
        <div className="space-y-2">
          <input className="w-full bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist outline-none focus:border-royal-amethyst"
            value={form.subject} onChange={e => setForm({ ...form, subject: e.target.value })} aria-label="Subject" />
          <textarea rows={7} className="w-full bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist outline-none focus:border-royal-amethyst font-mono leading-relaxed"
            value={form.body} onChange={e => setForm({ ...form, body: e.target.value })} aria-label="Body" />
          <div className="flex items-center gap-3">
            {msg.step > 1 && (
              <label className="text-xs text-soft-violet flex items-center gap-2">
                Wait
                <input type="number" min={0} max={60} className="w-16 bg-midnight-plum border border-overlay/10 rounded px-2 py-1 text-mist"
                  value={form.delay_days} onChange={e => setForm({ ...form, delay_days: e.target.value })} />
                days after step {msg.step - 1}
              </label>
            )}
            <div className="flex-1" />
            {err && <span className="text-xs text-rose-300">{err}</span>}
            <button onClick={() => setEditing(false)} className="text-sm text-soft-violet hover:text-mist px-3 py-1.5">Discard</button>
            <button onClick={save} disabled={saving} className="flex items-center gap-2 text-sm bg-royal-amethyst text-white px-4 py-1.5 rounded-lg font-semibold disabled:opacity-50">
              {saving && <Loader2 size={12} className="animate-spin" />} Save
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="text-sm font-semibold text-mist mb-1">{msg.subject}</div>
          <div className="text-sm text-mist/80 whitespace-pre-wrap leading-relaxed">{msg.body}</div>
          {msg.last_error && msg.status !== "sent" && <div className="mt-2 text-xs text-rose-300">{msg.last_error}</div>}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- add leads

function AddLeads({ campaignId, settings, onDone }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [picked, setPicked] = useState(new Set());
  const [sender, setSender] = useState("");
  const [steps, setSteps] = useState(3);
  const [progress, setProgress] = useState(null);
  const [result, setResult] = useState(null);

  useEffect(() => {
    setLoading(true);
    api.get(`/sequences/candidates?campaign_id=${encodeURIComponent(campaignId)}`)
      .then(r => setRows(r.data)).catch(() => setRows([])).finally(() => setLoading(false));
    setPicked(new Set()); setResult(null);
  }, [campaignId]);

  useEffect(() => { if (!sender && settings?.senders?.[0]) setSender(settings.senders[0].email); }, [settings, sender]);

  const open = rows.filter(r => !r.blocked && !Object.keys(r.sequence).some(s => s !== "draft" && s !== "cancelled"));
  const togglePick = (id) => setPicked(p => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const run = async () => {
    const ids = [...picked];
    const created = [], skipped = [];
    setProgress({ done: 0, total: ids.length }); setResult(null);
    for (let i = 0; i < ids.length; i += BATCH) {
      try {
        const r = await api.post("/sequences/generate", { campaign_id: campaignId, lead_ids: ids.slice(i, i + BATCH), from_email: sender, steps });
        created.push(...r.data.created); skipped.push(...r.data.skipped);
      } catch (e) {
        ids.slice(i, i + BATCH).forEach(id => skipped.push({ lead_id: id, reason: errMsg(e) }));
        if (e?.response?.status === 400) break; // settings problem: every batch would fail the same way
      }
      setProgress({ done: Math.min(ids.length, i + BATCH), total: ids.length });
    }
    setProgress(null);
    setResult({ created: created.length, skipped });
    setPicked(new Set());
    api.get(`/sequences/candidates?campaign_id=${encodeURIComponent(campaignId)}`).then(r => setRows(r.data)).catch(() => {});
  };

  const nameOf = (id) => rows.find(r => r.id === id)?.name || id;

  if (loading) return <div className="py-16 text-center"><Loader2 className="animate-spin mx-auto text-royal-amethyst" /></div>;
  if (!rows.length) return <Empty text="This campaign has no leads yet. Run Find Leads on the Campaigns page." />;

  return (
    <div className="space-y-4">
      <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 p-5 flex flex-wrap items-end gap-4">
        <label className="text-xs font-bold text-soft-violet uppercase tracking-widest flex flex-col gap-1.5">
          Send from
          <select value={sender} onChange={e => setSender(e.target.value)}
            className="bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist normal-case tracking-normal font-normal min-w-64">
            {!settings?.senders?.length && <option value="">Add a sender in Settings</option>}
            {settings?.senders?.map(s => <option key={s.email} value={s.email}>{s.name ? `${s.name} <${s.email}>` : s.email}</option>)}
          </select>
        </label>
        <label className="text-xs font-bold text-soft-violet uppercase tracking-widest flex flex-col gap-1.5">
          Emails per lead
          <select value={steps} onChange={e => setSteps(Number(e.target.value))}
            className="bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist normal-case tracking-normal font-normal">
            <option value={1}>1 (no follow-ups)</option>
            <option value={2}>2 (one follow-up)</option>
            <option value={3}>3 (two follow-ups)</option>
          </select>
        </label>
        <div className="flex-1" />
        <button onClick={run} disabled={!picked.size || !sender || !!progress}
          className="flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-royal-amethyst to-purple-600 text-white font-bold text-sm disabled:opacity-40 shadow-lg shadow-royal-amethyst/20">
          {progress ? <Loader2 size={16} className="animate-spin" /> : <Sparkles size={16} />}
          {progress ? `Writing ${progress.done}/${progress.total}…` : `Write sequences for ${picked.size || ""} lead${picked.size === 1 ? "" : "s"}`}
        </button>
      </div>

      {result && (
        <div className="p-4 rounded-xl border border-overlay/10 bg-overlay/5 text-sm space-y-2">
          <div className="flex items-center justify-between">
            <span><b className="text-mist">{result.created}</b> sequence{result.created === 1 ? "" : "s"} drafted and waiting for approval.</span>
            {result.created > 0 && <button onClick={onDone} className="text-royal-amethyst font-semibold hover:underline">Review drafts</button>}
          </div>
          {result.skipped.length > 0 && (
            <ul className="text-xs text-soft-violet space-y-1">
              {result.skipped.map(s => <li key={s.lead_id}>{nameOf(s.lead_id)}: {s.reason}</li>)}
            </ul>
          )}
        </div>
      )}

      <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 overflow-hidden">
        <div className="flex items-center gap-3 px-5 py-3 border-b border-overlay/5 text-xs text-soft-violet">
          <input type="checkbox" className="accent-royal-amethyst" aria-label="Select all leads that can be contacted"
            checked={open.length > 0 && open.every(r => picked.has(r.id))}
            onChange={() => setPicked(open.every(r => picked.has(r.id)) ? new Set() : new Set(open.map(r => r.id)))} />
          <Users size={14} /> {open.length} of {rows.length} leads can get a sequence
        </div>
        <div className="divide-y divide-overlay/5 max-h-[60vh] overflow-y-auto custom-scrollbar">
          {rows.map(r => {
            const started = Object.keys(r.sequence).filter(s => s !== "cancelled");
            const disabled = !!r.blocked || started.some(s => s !== "draft");
            return (
              <label key={r.id} className={`flex items-center gap-3 px-5 py-3 text-sm ${disabled ? "opacity-50" : "cursor-pointer hover:bg-overlay/5"}`}>
                <input type="checkbox" className="accent-royal-amethyst" disabled={disabled}
                  checked={picked.has(r.id)} onChange={() => togglePick(r.id)} />
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-mist truncate">{r.name || r.email || "Unknown"}</div>
                  <div className="text-xs text-soft-violet truncate">{[r.role, r.company, r.email].filter(Boolean).join(" · ")}</div>
                </div>
                <span className="text-xs text-soft-violet/80 text-right">
                  {r.blocked || (started.length ? `Sequence: ${started.map(s => STATUS[s]?.label || s).join(", ")}` : "")}
                </span>
                <span className={`w-10 text-right font-bold ${r.score > 75 ? "text-emerald-400" : r.score > 50 ? "text-amber-400" : "text-soft-violet"}`}>
                  {Math.round(r.score || 0)}
                </span>
              </label>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Empty({ text, action }) {
  return (
    <div className="theme-surface bg-slate/50 rounded-2xl border border-dashed border-overlay/10 py-16 text-center text-soft-violet">
      <Send size={32} className="mx-auto mb-3 opacity-30" />
      <p className="text-sm">{text}</p>
      {action}
    </div>
  );
}
