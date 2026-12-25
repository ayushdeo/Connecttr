
import React, { useState, useEffect } from 'react';
import { API } from '../config';
import {
    Mail,
    MessageSquare,
    CalendarCheck,
    ArrowUpRight,
    Database,
    Loader2,
    Trophy
} from 'lucide-react';
import { apiFetch } from "../utils/apiFetch";

export default function AnalyticsDashboard({ onNavigate }) {
    const [campaigns, setCampaigns] = useState([]);
    const [leads, setLeads] = useState([]);
    const [selectedCampaignId, setSelectedCampaignId] = useState("");
    const [days, setDays] = useState(90);
    const [summary, setSummary] = useState(null);
    const [loadingDb, setLoadingDb] = useState(true);

    useEffect(() => {
        const fetchDb = async () => {
            setLoadingDb(true);
            try {
                const [campRes, leadRes] = await Promise.all([
                    apiFetch(`${API}/campaigns`, { credentials: 'include' }),
                    apiFetch(`${API}/emailhub/leads`, { credentials: 'include' })
                ]);
                if (campRes.ok) setCampaigns(await campRes.json());
                if (leadRes.ok) setLeads(await leadRes.json());
            } catch (e) {
                console.error("Failed to load leads", e);
            } finally {
                setLoadingDb(false);
            }
        };
        fetchDb();
    }, []);

    // Every number comes from `events` rows on the server (Phase 5)
    useEffect(() => {
        const q = new URLSearchParams({ days: String(days) });
        if (selectedCampaignId) q.set("campaign_id", selectedCampaignId);
        setSummary(null);
        apiFetch(`${API}/analytics/summary?${q}`, { credentials: 'include' })
            .then(r => r.ok ? r.json() : null).then(setSummary).catch(() => setSummary(null));
    }, [days, selectedCampaignId]);

    const filteredLeads = selectedCampaignId
        ? leads.filter(l => l.campaign_id === selectedCampaignId)
        : leads;

    const handleDraftClick = (leadId) => {
        localStorage.setItem('active_lead_draft_id', leadId);
        if (onNavigate) onNavigate("emailhub");
    };

    const t = summary?.totals || {};
    const r = summary?.rates || {};
    const loading = !summary;
    const noSends = summary && t.contacted === 0;

    return (
        <div className="flex flex-col p-8 gap-8 min-h-screen text-mist font-sans max-w-7xl mx-auto w-full animate-in fade-in slide-in-from-bottom-4 duration-500">

            {/* Header + filters in one row */}
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
                <div>
                    <h1 className="text-3xl font-bold text-mist mb-2">Analytics</h1>
                    <p className="text-soft-violet">Counted per lead from sends, opens, replies and meetings. Last {days} days.</p>
                </div>
                <div className="flex gap-2">
                    <select aria-label="Campaign" value={selectedCampaignId} onChange={(e) => setSelectedCampaignId(e.target.value)}
                        className="bg-midnight-plum text-mist border border-overlay/10 rounded-lg px-4 py-2 text-sm font-semibold outline-none">
                        <option value="">All campaigns</option>
                        {campaigns.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </select>
                    <div className="flex p-1 bg-midnight-plum/50 rounded-lg border border-overlay/10">
                        {[30, 90, 365].map(d => (
                            <button key={d} onClick={() => setDays(d)}
                                className={`px-3 py-1 text-xs rounded-md font-semibold ${days === d ? "bg-royal-amethyst text-on-primary" : "text-soft-violet hover:text-mist"}`}>
                                {d === 365 ? "1y" : `${d}d`}
                            </button>
                        ))}
                    </div>
                </div>
            </div>

            {/* KPI Summary Row */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
                <StatCard label="Leads contacted" value={loading ? "…" : t.contacted}
                    hint={loading ? "" : `${t.found} leads found`} icon={<Mail size={18} className="text-lilac-mist" />} />
                <StatCard label="Reply rate" value={loading ? "…" : pctOf(r.reply_rate)}
                    hint={loading ? "" : t.contacted ? `${t.replied} of ${t.contacted} contacted` : "No emails sent yet"}
                    icon={<MessageSquare size={18} className="text-soft-violet" />} />
                <StatCard label="Meetings booked" value={loading ? "…" : t.meetings}
                    hint={loading ? "" : `${summary.upcoming_meetings} upcoming · ${pctOf(r.reply_to_meeting)} of replies`}
                    icon={<CalendarCheck size={18} className="text-royal-amethyst" />} />
                <StatCard label="Won" value={loading ? "…" : t.won}
                    hint={loading ? "" : `${t.lost} lost · ${t.bounced} bounced · ${t.unsubscribed} unsubscribed`}
                    icon={<Trophy size={18} className="text-lilac-mist" />} />
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <Panel title="Funnel" sub="Leads reaching each stage">
                    {loading ? <Spinner /> : t.found === 0 ? <EmptyState text="Run a campaign to see your funnel." /> : (
                        <div className="space-y-4">
                            {/* opens are no longer tracked: only older data has any */}
                            {summary.funnel.filter(f => f.stage !== "opened" || f.count > 0).map(f => (
                                <HBar key={f.stage} label={STAGE_LABEL[f.stage]} value={f.count} max={summary.funnel[0].count || 1}
                                    note={f.stage === "found" ? "" : pctOf(f.count && summary.funnel[0].count ? (100 * f.count / summary.funnel[0].count) : null) + " of found"} />
                            ))}
                        </div>
                    )}
                </Panel>

                <Panel title="Emails sent per day" sub="Last 28 days">
                    {loading ? <Spinner /> : <DailyBars daily={summary.daily} />}
                </Panel>
            </div>

            {noSends ? (
                <Panel title="Reply rates"><EmptyState text="Reply rates by step, variant, role and send hour appear once emails go out." /></Panel>
            ) : !loading && (
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                    <Panel title="Reply rate by step"><RateTable rows={summary.by_step} keyLabel={k => `Step ${k}`} /></Panel>
                    <Panel title="Reply rate by draft variant"><RateTable rows={summary.by_variant} keyLabel={k => `Variant ${k}`} empty="Only Email Hub sends carry a variant." /></Panel>
                    <Panel title="Reply rate by role"><RateTable rows={summary.by_persona} keyLabel={k => k} /></Panel>
                </div>
            )}

            {!loading && !noSends && (
                <Panel title="Best send hours (UTC)" sub="Bar height is emails sent at that hour; hover for the reply rate.">
                    <HourBars hours={summary.by_hour} />
                </Panel>
            )}

            {/* Campaign breakdown */}
            <Panel title="Campaigns">
                {loading ? <Spinner /> : summary.campaigns.length === 0 ? <EmptyState text="No campaign has leads yet." /> : (
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                            <thead>
                                <tr className="text-xs uppercase tracking-wider text-soft-violet text-right">
                                    <th className="text-left py-2 font-semibold">Campaign</th>
                                    <th className="py-2 font-semibold">Found</th><th className="py-2 font-semibold">Contacted</th>
                                    <th className="py-2 font-semibold">Replied</th><th className="py-2 font-semibold">Reply rate</th>
                                    <th className="py-2 font-semibold">Meetings</th><th className="py-2 font-semibold">Won</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-overlay/5">
                                {summary.campaigns.map(c => (
                                    <tr key={c.id} className="text-right text-mist">
                                        <td className="text-left py-2.5 font-medium">{c.name}</td>
                                        <td>{c.found}</td><td>{c.contacted}</td><td>{c.replied}</td>
                                        <td>{pctOf(c.reply_rate)}</td><td>{c.meetings}</td><td>{c.won}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </Panel>

            {/* Campaign Intelligence Repository */}
            <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 mt-4">
                <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-6 gap-4">
                    <div>
                        <h3 className="text-xl font-bold text-mist flex items-center gap-2">
                            <Database size={20} className="text-royal-amethyst" />
                            Discovered Leads Repository
                        </h3>
                        <p className="text-sm text-soft-violet mt-1">Review explicit AI matchmaking reasons and initiate organic outreach.</p>
                    </div>

                </div>

                <div className="overflow-x-auto custom-scrollbar rounded-xl border border-overlay/5 bg-midnight-plum/20">
                    <table className="w-full text-left border-collapse">
                        <thead>
                            <tr className="border-b border-overlay/10 text-xs uppercase tracking-wider text-soft-violet bg-midnight-plum/50">
                                <th className="py-4 pl-6 pr-4 font-semibold w-1/4">Contact & Role</th>
                                <th className="py-4 pr-4 font-semibold">Intent Score</th>
                                <th className="py-4 pr-4 font-semibold w-2/5">AI Match Logic</th>
                                <th className="py-4 pr-6 font-semibold text-right">Action</th>
                            </tr>
                        </thead>
                        <tbody className="text-sm align-top">
                            {loadingDb ? (
                                <tr>
                                    <td colSpan="4" className="py-12 text-center text-soft-violet">
                                        <Loader2 size={24} className="animate-spin text-royal-amethyst mx-auto mb-2" />
                                        Syncing datastore...
                                    </td>
                                </tr>
                            ) : filteredLeads.length === 0 ? (
                                <tr>
                                    <td colSpan="4" className="py-12 text-center text-soft-violet italic">
                                        No leads found in datastore for this selection.
                                    </td>
                                </tr>
                            ) : (
                                filteredLeads.map(lead => (
                                    <tr key={lead.id} className="border-b border-overlay/5 hover:bg-overlay/5 transition-colors group">
                                        <td className="py-5 pl-6 pr-4">
                                            <div className="font-semibold text-mist group-hover:text-lilac-mist transition-colors">
                                                {lead.name}
                                            </div>
                                            <div className="text-[11px] text-soft-violet flex items-center gap-1 mt-1 truncate max-w-[200px]">
                                                <span className="truncate">{lead.role || "Target Persona"}</span>
                                                <span className="w-1 h-1 rounded-full bg-overlay/20 flex-shrink-0"></span>
                                                <span className="truncate">{lead.company}</span>
                                            </div>
                                        </td>
                                        <td className="py-5 pr-4">
                                            <div className="flex flex-col justify-center">
                                                <span className={`text-lg font-bold ${lead.score > 75 ? "text-emerald-400" : lead.score > 50 ? "text-amber-400" : "text-rose-400"}`}>
                                                    {lead.score}
                                                </span>
                                                <span className="text-[10px] uppercase text-soft-violet font-bold tracking-wider">Metric</span>
                                            </div>
                                        </td>
                                        <td className="py-5 pr-4">
                                            <div className="flex flex-wrap gap-1.5">
                                                {(lead.match_reasons || []).map((r, i) => (
                                                    <span key={i} className="px-2 py-1 bg-royal-amethyst/10 border border-royal-amethyst/20 text-lilac-mist rounded text-[10px] uppercase font-bold tracking-wide shadow-sm">
                                                        {r}
                                                    </span>
                                                ))}
                                                {(!lead.match_reasons || lead.match_reasons.length === 0) && (
                                                    <span className="text-xs text-soft-violet italic">No explicit signals mapped.</span>
                                                )}
                                            </div>
                                        </td>
                                        <td className="py-5 pr-6 text-right align-middle">
                                            <button 
                                                onClick={() => handleDraftClick(lead.id)}
                                                className="px-4 py-2 bg-overlay/5 hover:bg-royal-amethyst hover:text-on-primary border border-overlay/10 hover:border-royal-amethyst rounded-xl transition-all text-xs font-bold text-mist inline-flex items-center gap-2 shadow-lg shadow-transparent hover:shadow-royal-amethyst/20"
                                            >
                                                Draft Email <ArrowUpRight size={14} />
                                            </button>
                                        </td>
                                    </tr>
                                ))
                            )}
                        </tbody>
                    </table>
                </div>
            </div>

        </div>
    );
}

// --- Helpers ---

const STAGE_LABEL = { found: "Found", contacted: "Contacted", opened: "Opened", replied: "Replied", meetings: "Meeting", won: "Won" };

function pctOf(v) {
    return v === null || v === undefined ? "—" : `${Number(v).toFixed(1)}%`;
}

// --- Subcomponents ---

const Spinner = () => <div className="py-10 flex justify-center"><Loader2 className="animate-spin text-royal-amethyst" /></div>;

const EmptyState = ({ text }) => (
    <div className="flex-1 flex items-center justify-center text-sm text-soft-violet italic py-8">{text}</div>
);

const Panel = ({ title, sub, children }) => (
    <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 flex flex-col">
        <div className="mb-5">
            <h3 className="text-lg font-semibold text-mist">{title}</h3>
            {sub && <p className="text-xs text-soft-violet mt-0.5">{sub}</p>}
        </div>
        {children}
    </div>
);

const HBar = ({ label, value, max, note }) => (
    <div className="flex items-center gap-4" title={`${label}: ${value}`}>
        <span className="text-sm w-24 text-soft-violet">{label}</span>
        <div className="flex-1 h-2.5 bg-midnight-plum rounded-full overflow-hidden">
            <div className="h-full bg-royal-amethyst rounded-full" style={{ width: `${max ? (value / max) * 100 : 0}%` }} />
        </div>
        <span className="text-sm text-mist w-10 text-right tabular-nums">{value}</span>
        <span className="text-[11px] text-soft-violet w-24 text-right">{note}</span>
    </div>
);

// One series per chart, one hue; values on hover and in the tooltip text.
const DailyBars = ({ daily }) => {
    const max = Math.max(1, ...daily.map(d => d.sent));
    if (daily.every(d => d.sent === 0 && d.replied === 0)) return <EmptyState text="No emails sent in the last 28 days." />;
    return (
        <>
            <div className="flex items-end gap-[2px] h-48">
                {daily.map(d => (
                    <div key={d.day} className="flex-1 h-full flex items-end group relative">
                        <div className="w-full bg-royal-amethyst/70 group-hover:bg-royal-amethyst rounded-t-[4px]"
                            style={{ height: `${d.sent ? Math.max(2, (d.sent / max) * 100) : 0}%` }} />
                        <div className="absolute bottom-full mb-2 left-1/2 -translate-x-1/2 bg-ink text-mist text-xs py-1 px-2 rounded opacity-0 group-hover:opacity-100 whitespace-nowrap border border-overlay/10 pointer-events-none z-10">
                            {fmtDay(d.day)}: {d.sent} sent · {d.replied} replies
                        </div>
                    </div>
                ))}
            </div>
            <div className="border-t border-overlay/10 mt-1 pt-2 flex justify-between text-xs text-soft-violet">
                <span>{fmtDay(daily[0].day)}</span><span>{fmtDay(daily[daily.length - 1].day)}</span>
            </div>
        </>
    );
};

const HourBars = ({ hours }) => {
    const max = Math.max(1, ...hours.map(h => h.sent));
    return (
        <>
            <div className="flex items-end gap-[2px] h-32">
                {hours.map(h => (
                    <div key={h.key} className="flex-1 h-full flex items-end group relative">
                        <div className="w-full bg-royal-amethyst/70 group-hover:bg-royal-amethyst rounded-t-[4px]"
                            style={{ height: `${h.sent ? Math.max(3, (h.sent / max) * 100) : 0}%` }} />
                        <div className="absolute bottom-full mb-2 left-1/2 -translate-x-1/2 bg-ink text-mist text-xs py-1 px-2 rounded opacity-0 group-hover:opacity-100 whitespace-nowrap border border-overlay/10 pointer-events-none z-10">
                            {String(h.key).padStart(2, "0")}:00 · {h.sent} sent · reply rate {pctOf(h.reply_rate)}
                        </div>
                    </div>
                ))}
            </div>
            <div className="border-t border-overlay/10 mt-1 pt-2 flex justify-between text-xs text-soft-violet">
                <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:00</span>
            </div>
        </>
    );
};

const RateTable = ({ rows, keyLabel, empty = "No data yet." }) => (
    rows.length === 0 ? <EmptyState text={empty} /> : (
        <table className="w-full text-sm">
            <thead>
                <tr className="text-xs text-soft-violet text-right"><th className="text-left font-semibold pb-2"></th><th className="font-semibold pb-2">Sent</th><th className="font-semibold pb-2">Replied</th><th className="font-semibold pb-2">Rate</th></tr>
            </thead>
            <tbody className="divide-y divide-overlay/5">
                {rows.map(r => (
                    <tr key={String(r.key)} className="text-right text-mist tabular-nums">
                        <td className="text-left py-2">{keyLabel(r.key)}</td><td>{r.sent}</td><td>{r.replied}</td><td>{pctOf(r.reply_rate)}</td>
                    </tr>
                ))}
            </tbody>
        </table>
    )
);

function fmtDay(iso) {
    return new Date(iso + "T00:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const StatCard = ({ label, value, hint, icon }) => (
    <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 hover:border-royal-amethyst/30 transition-all duration-300">
        <div className="flex justify-between items-start mb-4">
            <div className="p-2 bg-overlay/5 rounded-lg border border-overlay/5">{icon}</div>
        </div>
        <div>
            <p className="text-2xl font-bold text-mist mb-1 tabular-nums">{value}</p>
            <p className="text-xs font-semibold text-soft-violet uppercase tracking-wider">{label}</p>
            {hint && <p className="text-[11px] text-soft-violet mt-1">{hint}</p>}
        </div>
    </div>
);
