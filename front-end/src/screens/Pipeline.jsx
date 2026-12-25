import React, { useCallback, useEffect, useState } from "react";
import { CalendarCheck, Loader2, CalendarPlus, Clock, MessageSquare, Ban, X } from "lucide-react";
import api from "../utils/api";
import { errMsg } from "./Outreach";

// Phase 4 pipeline: New -> Contacted -> Replied -> Meeting booked -> Won / Lost.
// Cards move by drag and drop or the stage menu; a booked meeting (Cal.com or
// recorded here) moves the lead to "Meeting booked" by itself.

const STAGE_STYLE = {
  "New": "border-t-soft-violet/40",
  "Contacted": "border-t-lilac-mist/60",
  "Replied": "border-t-amber-400/70",
  "Meeting booked": "border-t-royal-amethyst",
  "Won": "border-t-emerald-400",
  "Lost": "border-t-rose-400/60",
};
const CATEGORY_LABEL = {
  meeting: "Wants to meet", positive: "Interested", question: "Has a question", objection: "Objection",
  later: "Later", referral: "Referral", not_interested: "Not interested", unsubscribe: "Unsubscribed",
};

const fmt = (iso) => iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";

export default function Pipeline({ onNavigate }) {
  const [campaigns, setCampaigns] = useState([]);
  const [campaignId, setCampaignId] = useState("");
  const [board, setBoard] = useState(null);
  const [meetings, setMeetings] = useState([]);
  const [dragId, setDragId] = useState(null);
  const [booking, setBooking] = useState(null);
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    try {
      const [b, m] = await Promise.all([
        api.get(`/board${campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : ""}`),
        api.get("/meetings"),
      ]);
      setBoard(b.data); setMeetings(m.data);
    } catch (e) {
      setNote(errMsg(e, "Could not load the pipeline"));
    }
  }, [campaignId]);

  useEffect(() => { api.get("/campaigns").then(r => setCampaigns(r.data)).catch(() => {}); }, []);
  useEffect(() => { load(); }, [load]);

  const move = async (leadId, stage) => {
    if (stage === "Meeting booked") {
      const lead = Object.values(board.columns).flat().find(c => c.id === leadId);
      setBooking(lead); // ask for the time instead of booking a meeting with no date
      return;
    }
    setNote("");
    try {
      await api.patch(`/board/leads/${leadId}`, { stage });
      await load();
    } catch (e) {
      setNote(errMsg(e, "Could not move the lead"));
    }
  };

  const upcoming = meetings.filter(m => m.status === "booked" && (!m.start_time || new Date(m.start_time + (m.start_time.endsWith("Z") ? "" : "Z")) >= new Date(Date.now() - 3600e3)));

  return (
    <div className="flex flex-col p-8 gap-6 min-h-screen text-mist font-sans w-full">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-mist mb-2">Pipeline</h1>
          <p className="text-soft-violet">From first email to booked meeting. Drag a card to move it.</p>
        </div>
        <select className="bg-midnight-plum text-mist border border-overlay/10 rounded-lg px-4 py-2 text-sm font-semibold outline-none"
          value={campaignId} onChange={e => setCampaignId(e.target.value)} aria-label="Campaign">
          <option value="">All campaigns</option>
          {campaigns.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </div>
      {note && <div className="text-sm text-rose-300">{note}</div>}

      {upcoming.length > 0 && (
        <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 p-5">
          <h3 className="text-sm font-bold text-soft-violet uppercase tracking-wider mb-3 flex items-center gap-2">
            <CalendarCheck size={16} className="text-royal-amethyst" /> Upcoming meetings
          </h3>
          <div className="flex flex-wrap gap-3">
            {upcoming.slice(0, 8).map(m => (
              <div key={m.id} className="px-4 py-3 rounded-xl bg-royal-amethyst/10 border border-royal-amethyst/20 min-w-56">
                <div className="font-semibold text-mist text-sm">{m.lead_name || m.lead_email}</div>
                <div className="text-xs text-soft-violet">{m.lead_company}</div>
                <div className="text-xs text-lilac-mist mt-1 flex items-center gap-1">
                  <Clock size={11} /> {m.start_time ? fmt(m.start_time.endsWith("Z") ? m.start_time : m.start_time + "Z") : "Time not set"} · {m.source === "calcom" ? "Cal.com" : "added by hand"}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {!board ? (
        <div className="py-20 text-center"><Loader2 className="animate-spin mx-auto text-royal-amethyst" /></div>
      ) : (
        <div className="grid grid-flow-col auto-cols-[minmax(200px,1fr)] gap-4 overflow-x-auto pb-4 custom-scrollbar">
          {board.stages.map(stage => (
            <div key={stage}
              onDragOver={e => e.preventDefault()}
              onDrop={() => { if (dragId) move(dragId, stage); setDragId(null); }}
              className={`theme-surface bg-slate/60 rounded-2xl border border-overlay/5 border-t-4 ${STAGE_STYLE[stage]} flex flex-col max-h-[70vh]`}>
              <div className="px-4 py-3 flex items-center justify-between">
                <span className="font-semibold text-sm text-mist">{stage}</span>
                <span className="text-xs text-soft-violet bg-overlay/5 rounded-full px-2 py-0.5">{board.columns[stage].length}</span>
              </div>
              <div className="flex-1 overflow-y-auto custom-scrollbar px-3 pb-3 space-y-2">
                {board.columns[stage].length === 0 && <div className="text-xs text-soft-violet italic text-center py-6">Empty</div>}
                {board.columns[stage].map(card => (
                  <Card key={card.id} card={card} stage={stage} stages={board.stages}
                    onDrag={() => setDragId(card.id)} onMove={move}
                    onOpen={() => { localStorage.setItem("active_lead_draft_id", card.id); onNavigate?.("emailhub"); }} />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {booking && <BookDialog lead={booking} onClose={() => setBooking(null)} onBooked={() => { setBooking(null); load(); }} />}
    </div>
  );
}

function Card({ card, stage, stages, onDrag, onMove, onOpen }) {
  return (
    <div draggable onDragStart={onDrag}
      className="bg-midnight-plum/70 rounded-xl border border-overlay/5 p-3 cursor-grab active:cursor-grabbing hover:border-royal-amethyst/30 transition-colors">
      <button onClick={onOpen} className="text-left w-full">
        <div className="font-semibold text-sm text-mist truncate">{card.name || card.email || "Unknown"}</div>
        <div className="text-xs text-soft-violet truncate">{[card.role, card.company].filter(Boolean).join(" · ")}</div>
      </button>
      <div className="flex flex-wrap gap-1 mt-2">
        {card.reply_category && (
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-300 border border-amber-500/20 flex items-center gap-1">
            <MessageSquare size={9} /> {CATEGORY_LABEL[card.reply_category] || card.reply_category}
          </span>
        )}
        {card.follow_up_at && (
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-overlay/5 text-soft-violet border border-overlay/10">
            Follow up {card.follow_up_at}
          </span>
        )}
        {card.next_meeting && (
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-royal-amethyst/15 text-lilac-mist border border-royal-amethyst/30">
            {fmt(card.next_meeting.endsWith("Z") ? card.next_meeting : card.next_meeting + "Z")}
          </span>
        )}
        {card.status === "Bounced" && <span className="text-[10px] px-2 py-0.5 rounded-full bg-rose-500/10 text-rose-300 border border-rose-500/20">Bounced</span>}
        {card.do_not_contact && <span className="text-[10px] px-2 py-0.5 rounded-full bg-rose-500/10 text-rose-300 border border-rose-500/20 flex items-center gap-1"><Ban size={9} /> Do not contact</span>}
      </div>
      <label className="sr-only" htmlFor={`stage-${card.id}`}>Stage of {card.name || card.email}</label>
      <select id={`stage-${card.id}`} value={stage} onChange={e => onMove(card.id, e.target.value)}
        className="mt-2 w-full bg-transparent text-[11px] text-soft-violet border border-overlay/10 rounded px-1.5 py-1 outline-none">
        {stages.map(s => <option key={s} value={s}>{s === stage ? `Stage: ${s}` : `Move to ${s}`}</option>)}
      </select>
    </div>
  );
}

function BookDialog({ lead, onClose, onBooked }) {
  const [when, setWhen] = useState("");
  const [title, setTitle] = useState("Intro call");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const save = async () => {
    setBusy(true); setErr("");
    try {
      // datetime-local is local time; the API stores UTC
      const start = when ? new Date(when).toISOString() : null;
      await api.post("/meetings", { lead_id: lead.id, start_time: start, title });
      onBooked();
    } catch (e) {
      setErr(errMsg(e, "Could not save the meeting"));
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="Record meeting">
      <div className="theme-surface bg-slate rounded-2xl border border-overlay/10 p-6 w-full max-w-md space-y-4 shadow-2xl">
        <div className="flex items-center justify-between">
          <h3 className="font-bold text-mist flex items-center gap-2"><CalendarPlus size={18} className="text-royal-amethyst" /> Meeting with {lead?.name || lead?.email}</h3>
          <button onClick={onClose} aria-label="Close" className="text-soft-violet hover:text-mist"><X size={18} /></button>
        </div>
        <p className="text-xs text-soft-violet">Bookings through your Cal.com link are recorded automatically. Use this for meetings set up another way.</p>
        <label className="block text-xs font-bold text-soft-violet uppercase tracking-widest">
          Title
          <input value={title} onChange={e => setTitle(e.target.value)}
            className="mt-1.5 w-full bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist normal-case tracking-normal font-normal" />
        </label>
        <label className="block text-xs font-bold text-soft-violet uppercase tracking-widest">
          When
          <input type="datetime-local" value={when} onChange={e => setWhen(e.target.value)}
            className="mt-1.5 w-full bg-midnight-plum border border-overlay/10 rounded-lg px-3 py-2 text-sm text-mist normal-case tracking-normal font-normal" />
        </label>
        {err && <div className="text-xs text-rose-300">{err}</div>}
        <div className="flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 text-sm text-soft-violet hover:text-mist">Cancel</button>
          <button onClick={save} disabled={busy} className="px-4 py-2 text-sm rounded-lg bg-royal-amethyst text-on-primary font-semibold disabled:opacity-50 flex items-center gap-2">
            {busy && <Loader2 size={14} className="animate-spin" />} Save meeting
          </button>
        </div>
      </div>
    </div>
  );
}
