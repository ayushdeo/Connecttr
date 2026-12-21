import React, { useEffect, useState } from "react";
import { Gauge, History, PauseCircle, PlayCircle, Trash2 } from "lucide-react";
import api from "../utils/api";

// The organization's own controls (app/api/org_lifecycle.py): cold email on or
// paused, today's limits, how long prospects are kept, deleting the organization.

const PERIODS = [[90, "3 months"], [180, "6 months"], [365, "12 months"], [730, "24 months"]];
const LIMIT_LABELS = { sends: "Cold emails", discoveries: "Lead searches", ai: "AI jobs" };

const errMsg = (e, fallback) => {
  const d = e.response?.data?.detail;
  return typeof d === "string" ? d : fallback;
};
const day = iso => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });

const card = "theme-surface bg-slate rounded-2xl border border-overlay/5 shadow-lg p-5";
const button = "inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold border border-overlay/20 text-mist hover:bg-overlay/5 disabled:opacity-50";
const danger = "inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-semibold bg-rose-700 text-white hover:bg-rose-800 disabled:opacity-50";

function Card({ id, title, icon, children }) {
  return (
    <section className={card} aria-labelledby={id}>
      <h3 id={id} className="font-bold text-mist flex items-center gap-2 mb-3">{icon}{title}</h3>
      {children}
    </section>
  );
}

export default function OrgControls({ role }) {
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [typed, setTyped] = useState("");

  useEffect(() => {
    api.get("/orgs/status").then(r => setS(r.data)).catch(e => setError(errMsg(e, "Could not load the organization's status")));
  }, []);

  const run = async (call, done) => {
    setBusy(true); setError(""); setNote("");
    try {
      setS((await call()).data);
      setNote(done);
      return true;
    } catch (e) {
      setError(errMsg(e, "That didn't work. Please try again."));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const resume = () => {
    if (s.sending_paused?.automatic &&
      !window.confirm("Sending was paused to protect your domain. Have you fixed the cause? If bounces or complaints stay high, it will pause again.")) return;
    run(() => api.post("/orgs/sending/resume"), "Cold email resumed. Waiting emails go out within 30 minutes.");
  };
  const changePeriod = days => {
    if (days < s.prospect_retention_days &&
      !window.confirm("Prospects with no activity for longer than this will be deleted for good, usually within a day. Continue?")) return;
    run(() => api.put("/orgs/retention", { prospect_days: days }), "Saved.");
  };
  const scheduleDeletion = async (e) => {
    e.preventDefault();
    if (await run(() => api.post("/orgs/deletion", { confirm_name: typed }), "Deletion scheduled.")) {
      setDeleting(false); setTyped("");
    }
  };

  if (!s) return error ? <p role="alert" className="text-sm text-rose-600 dark:text-rose-300">{error}</p> : null;

  const periods = PERIODS.some(([d]) => d === s.prospect_retention_days) || !s.prospect_retention_days
    ? PERIODS : [...PERIODS, [s.prospect_retention_days, `${s.prospect_retention_days} days`]].sort((a, b) => a[0] - b[0]);

  return (
    <div className="space-y-6 mt-8">
      <div role="status" className="sr-only">{note}</div>
      {note && <p aria-hidden="true" className="text-sm text-mist">{note}</p>}
      {error && <p role="alert" className="text-sm text-rose-600 dark:text-rose-300">{error}</p>}

      {s.delete_after && (
        <div className={`${card} border-rose-500/40`}>
          <p className="text-mist font-semibold">This organization will be deleted on {day(s.delete_after)}.</p>
          <p className="text-sm text-soft-violet mt-1">Cold email and lead searches are off until then. After that date nothing can be recovered from Connecttr.</p>
          {role === "owner" && (
            <button className={`${button} mt-3`} disabled={busy}
              onClick={() => run(() => api.delete("/orgs/deletion"), "Deletion cancelled.")}>Keep the organization</button>
          )}
        </div>
      )}

      <Card id="oc-sending" title="Cold email" icon={<Gauge size={18} className="text-soft-violet" />}>
        {s.sending_paused ? (
          <>
            <p className="text-sm text-mist"><strong>Paused</strong> since {day(s.sending_paused.at)}. {s.sending_paused.reason}</p>
            <p className="text-sm text-soft-violet mt-1">Approved emails wait. You can still answer people who replied.</p>
            <button className={`${button} mt-3`} disabled={busy || !!s.delete_after} onClick={resume}><PlayCircle size={16} />Resume cold email</button>
          </>
        ) : (
          <>
            <p className="text-sm text-soft-violet">
              {s.delete_after ? "Off while the organization is scheduled for deletion."
                : "On. It pauses by itself if more than 8% of the last 7 days' emails bounce (at least 5), or more than 0.3% are reported as spam (at least 2)."}
            </p>
            {!s.delete_after && (
              <button className={`${button} mt-3`} disabled={busy}
                onClick={() => run(() => api.post("/orgs/sending/pause", {}), "Cold email paused.")}><PauseCircle size={16} />Pause cold email</button>
            )}
          </>
        )}
        <dl className="grid sm:grid-cols-3 gap-4 mt-5 pt-4 border-t border-overlay/5">
          {Object.entries(s.limits).map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-soft-violet">{LIMIT_LABELS[k] || k} today</dt>
              <dd className="text-mist font-semibold tabular-nums">{v.used} of {v.limit}</dd>
            </div>
          ))}
        </dl>
        <p className="text-xs text-soft-violet mt-3">Shared by everyone in the organization. Resets at midnight UTC.</p>
      </Card>

      <Card id="oc-retention" title="Data retention" icon={<History size={18} className="text-soft-violet" />}>
        <label htmlFor="oc-period" className="block text-sm text-mist mb-2">Delete prospects after no activity for</label>
        <select id="oc-period" value={s.prospect_retention_days} disabled={busy} aria-describedby="oc-period-help"
          onChange={e => changePeriod(Number(e.target.value))}
          className="bg-midnight-plum border border-overlay/20 rounded-lg px-3 py-2 text-mist text-sm">
          {!s.prospect_retention_days && <option value={0}>Never</option>}
          {periods.map(([d, label]) => <option key={d} value={d}>{label}</option>)}
        </select>
        <p id="oc-period-help" className="text-xs text-soft-violet mt-2">
          Removes the person, their emails and their history. Won deals and your do-not-contact list are kept.
        </p>
      </Card>

      {role === "owner" && !s.delete_after && (
        <Card id="oc-delete" title="Delete organization" icon={<Trash2 size={18} className="text-rose-600 dark:text-rose-300" />}>
          <p className="text-sm text-soft-violet">
            Deletes every campaign, prospect, email and member account, and disconnects your mailboxes. Cold email stops
            right away; the data is deleted after {s.deletion_grace_days} days, and you can change your mind until then.
          </p>
          {!deleting ? (
            <button className={`${button} mt-3`} onClick={() => setDeleting(true)}>Delete this organization</button>
          ) : (
            <form onSubmit={scheduleDeletion} className="mt-4 space-y-3">
              <label htmlFor="oc-confirm" className="block text-sm text-mist">Type <strong>{s.name}</strong> to confirm</label>
              <input id="oc-confirm" autoFocus autoComplete="off" value={typed} onChange={e => setTyped(e.target.value)}
                className="w-full max-w-sm bg-midnight-plum border border-overlay/20 rounded-lg px-3 py-2 text-mist text-sm" />
              <div className="flex gap-3">
                <button type="submit" className={danger} disabled={busy || typed.trim() !== s.name.trim()}>Schedule deletion</button>
                <button type="button" className={button} onClick={() => { setDeleting(false); setTyped(""); }}>Cancel</button>
              </div>
            </form>
          )}
        </Card>
      )}
    </div>
  );
}
