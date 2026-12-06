
import React, { useState, useEffect } from 'react';
import { API } from '../config';
import {
    Users,
    Mail,
    MousePointer2,
    MessageSquare,
    ArrowUpRight,
    Database,
    Loader2
} from 'lucide-react';
import { apiFetch } from "../utils/apiFetch";

export default function AnalyticsDashboard({ onNavigate }) {
    const [campaigns, setCampaigns] = useState([]);
    const [leads, setLeads] = useState([]);
    const [selectedCampaignId, setSelectedCampaignId] = useState("");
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
                console.error("Failed to load intelligence DB", e);
            } finally {
                setLoadingDb(false);
            }
        };
        fetchDb();
    }, []);

    const filteredLeads = selectedCampaignId 
        ? leads.filter(l => l.campaign_id === selectedCampaignId)
        : leads;

    const handleDraftClick = (leadId) => {
        localStorage.setItem('active_lead_draft_id', leadId);
        if (onNavigate) {
            onNavigate("emailhub");
        }
    };

    // Every number below is computed from this org's leads (F8: no mock data)
    const stats = computeStats(filteredLeads);
    const campaignRows = campaigns
        .map(c => ({ id: c.id, name: c.name, ...computeStats(leads.filter(l => l.campaign_id === c.id)) }))
        .filter(r => r.found > 0)
        .sort((a, b) => b.contacted - a.contacted || b.found - a.found)
        .slice(0, 5);
    const trend = leadsPerDay(filteredLeads, 28);
    const trendMax = Math.max(1, ...trend.map(d => d.count));

    return (
        <div className="flex flex-col p-8 gap-8 min-h-screen text-mist font-sans max-w-7xl mx-auto w-full animate-in fade-in slide-in-from-bottom-4 duration-500">

            {/* Header */}
            <div>
                <h1 className="text-3xl font-bold text-mist mb-2">Analytics</h1>
                <p className="text-soft-violet text-lg">
                    {selectedCampaignId ? "Numbers for the selected campaign." : "Numbers across all your campaigns."}
                </p>
            </div>

            {/* KPI Summary Row */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
                <StatCard label="Leads Found" value={loadingDb ? "…" : stats.found}
                    icon={<Users size={18} className="text-royal-amethyst" />} />
                <StatCard label="Leads Contacted" value={loadingDb ? "…" : stats.contacted}
                    icon={<Mail size={18} className="text-lilac-mist" />} />
                <StatCard label="Open Rate" value={loadingDb ? "…" : pct(stats.opened, stats.contacted)}
                    hint={stats.contacted ? `${stats.opened} of ${stats.contacted} contacted` : "Not enough data yet"}
                    icon={<MousePointer2 size={18} className="text-soft-violet" />} />
                <StatCard label="Reply Rate" value={loadingDb ? "…" : pct(stats.replied, stats.contacted)}
                    hint={stats.contacted ? `${stats.replied} of ${stats.contacted} contacted` : "Not enough data yet"}
                    icon={<MessageSquare size={18} className="text-emerald-400" />} />
            </div>

            {/* Trends Section */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 flex flex-col h-80">
                    <div className="flex justify-between items-center mb-6">
                        <h3 className="text-lg font-semibold text-mist">Leads Added</h3>
                        <span className="text-xs text-soft-violet bg-overlay/5 px-2 py-1 rounded-md">Last 28 days</span>
                    </div>
                    {trend.every(d => d.count === 0) ? (
                        <EmptyState text="No leads added in the last 28 days." />
                    ) : (
                        <>
                            <div className="flex-1 flex items-end justify-between gap-1 px-2 pb-2">
                                {trend.map((d) => (
                                    <div key={d.label}
                                        className="w-full bg-royal-amethyst/30 hover:bg-royal-amethyst/60 transition-colors rounded-t-sm relative group"
                                        style={{ height: `${Math.max(2, (d.count / trendMax) * 100)}%` }}>
                                        <div className="absolute -top-8 left-1/2 -translate-x-1/2 bg-ink text-mist text-xs py-1 px-2 rounded opacity-0 group-hover:opacity-100 transition-opacity whitespace-nowrap border border-overlay/10 pointer-events-none">
                                            {d.label}: {d.count}
                                        </div>
                                    </div>
                                ))}
                            </div>
                            <div className="border-t border-overlay/5 mt-2 pt-2 flex justify-between text-xs text-soft-violet">
                                <span>{trend[0].label}</span>
                                <span>{trend[trend.length - 1].label}</span>
                            </div>
                        </>
                    )}
                </div>

                <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 flex flex-col h-80">
                    <h3 className="text-lg font-semibold text-mist mb-6">Outreach Funnel</h3>
                    {stats.found === 0 ? (
                        <EmptyState text="Run a campaign to see your funnel." />
                    ) : (
                        <div className="space-y-5 flex flex-col justify-center flex-1">
                            <FunnelBar label="Found" count={stats.found} total={stats.found} color="bg-lilac-mist" />
                            <FunnelBar label="Contacted" count={stats.contacted} total={stats.found} color="bg-soft-violet" />
                            <FunnelBar label="Opened" count={stats.opened} total={stats.found} color="bg-royal-amethyst/70" />
                            <FunnelBar label="Replied" count={stats.replied} total={stats.found} color="bg-royal-amethyst" />
                            <FunnelBar label="Bounced" count={stats.bounced} total={stats.found} color="bg-rose-400/70" />
                        </div>
                    )}
                </div>
            </div>

            {/* Campaign breakdown */}
            <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5">
                <h3 className="text-lg font-semibold text-mist mb-4">Campaigns</h3>
                {campaignRows.length === 0 ? (
                    <EmptyState text="No campaign has leads yet." />
                ) : (
                    <div className="space-y-4">
                        {campaignRows.map(r => (
                            <CampaignRow key={r.id} name={r.name} found={r.found} sent={r.contacted}
                                openRate={pct(r.opened, r.contacted)} replyRate={pct(r.replied, r.contacted)} />
                        ))}
                    </div>
                )}
            </div>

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
                    
                    <select
                        className="bg-midnight-plum text-mist border border-overlay/10 rounded-lg px-4 py-2 focus:outline-none focus:border-royal-amethyst/60 font-semibold text-sm appearance-none outline-none shadow-inner"
                        value={selectedCampaignId}
                        onChange={(e) => setSelectedCampaignId(e.target.value)}
                    >
                        <option value="">All Campaigns</option>
                        {campaigns.map(c => (
                            <option key={c.id} value={c.id}>{c.name}</option>
                        ))}
                    </select>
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
                                                <span className="text-[10px] uppercase text-soft-violet/50 font-bold tracking-wider">Metric</span>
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
                                                    <span className="text-xs text-mist/30 italic">No explicit signals mapped.</span>
                                                )}
                                            </div>
                                        </td>
                                        <td className="py-5 pr-6 text-right align-middle">
                                            <button 
                                                onClick={() => handleDraftClick(lead.id)}
                                                className="px-4 py-2 bg-overlay/5 hover:bg-royal-amethyst hover:text-white border border-overlay/10 hover:border-royal-amethyst rounded-xl transition-all text-xs font-bold text-mist inline-flex items-center gap-2 shadow-lg shadow-transparent hover:shadow-royal-amethyst/20"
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

const CONTACTED = new Set(["Sent", "Opened", "Clicked", "Responded", "Bounced", "SpamComplaint"]);
const OPENED = new Set(["Opened", "Clicked", "Responded"]);

function computeStats(list) {
    const by = (set) => list.filter(l => set.has(l.status)).length;
    return {
        found: list.length,
        contacted: by(CONTACTED),
        opened: by(OPENED),
        replied: list.filter(l => l.status === "Responded").length,
        bounced: list.filter(l => l.status === "Bounced").length,
    };
}

function pct(n, d) {
    return d ? `${((n / d) * 100).toFixed(1)}%` : "—";
}

function leadsPerDay(list, days) {
    const dayMs = 86400000;
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const start = today.getTime() - (days - 1) * dayMs;
    const buckets = Array.from({ length: days }, (_, i) => ({
        label: new Date(start + i * dayMs).toLocaleDateString(undefined, { month: "short", day: "2-digit" }),
        count: 0,
    }));
    list.forEach(l => {
        // created_at is Unix seconds (float) on new rows; older rows may lack it
        const t = typeof l.created_at === "number" ? l.created_at * 1000 : Date.parse(l.created_at || "");
        if (!Number.isFinite(t) || t < start) return;
        const idx = Math.floor((t - start) / dayMs);
        if (idx >= 0 && idx < days) buckets[idx].count += 1;
    });
    return buckets;
}

// --- Subcomponents ---

const EmptyState = ({ text }) => (
    <div className="flex-1 flex items-center justify-center text-sm text-soft-violet/70 italic py-8">{text}</div>
);

const FunnelBar = ({ label, count, total, color }) => (
    <div className="flex items-center gap-4">
        <span className="text-sm w-20 text-soft-violet">{label}</span>
        <div className="flex-1 h-2 bg-midnight-plum rounded-full overflow-hidden">
            <div className={`h-full ${color} rounded-full`} style={{ width: `${total ? (count / total) * 100 : 0}%` }}></div>
        </div>
        <span className="text-xs text-mist w-10 text-right">{count}</span>
    </div>
);

const StatCard = ({ label, value, hint, icon }) => (
    <div className="theme-surface bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 hover:border-royal-amethyst/30 transition-all duration-300">
        <div className="flex justify-between items-start mb-4">
            <div className="p-2 bg-overlay/5 rounded-lg border border-overlay/5">
                {icon}
            </div>
        </div>
        <div>
            <p className="text-2xl font-bold text-mist mb-1">{value}</p>
            <p className="text-xs font-semibold text-soft-violet uppercase tracking-wider">{label}</p>
            {hint && <p className="text-[11px] text-soft-violet/70 mt-1">{hint}</p>}
        </div>
    </div>
);

const CampaignRow = ({ name, found, sent, openRate, replyRate }) => (
    <div className="flex items-center justify-between p-4 bg-overlay/5 rounded-xl border border-overlay/5 transition-colors hover:bg-overlay/10 hover:border-overlay/10 group cursor-default">
        <div>
            <p className="font-semibold text-mist group-hover:text-lilac-mist transition-colors">{name}</p>
            <p className="text-xs text-soft-violet">{found} leads · {sent} contacted</p>
        </div>
        <div className="flex items-center gap-6 text-right">
            <div>
                <p className="text-sm font-bold text-mist">{openRate}</p>
                <p className="text-[10px] text-soft-violet uppercase">Open</p>
            </div>
            <div>
                <p className="text-sm font-bold text-royal-amethyst">{replyRate}</p>
                <p className="text-[10px] text-soft-violet uppercase">Reply</p>
            </div>
        </div>
    </div>
);
