import React, { useEffect, useState, useCallback, useRef } from "react";
import { createPortal } from "react-dom";
import StartNewCampaign from "./StartNewCampaign";
import EnterKeywords from "./EnterKeywords";
import LoadingScreen from "./LoadingScreen";
import { API } from "../config";
import {
  Search, Plus, ExternalLink, ArrowRight, Activity, Globe, FileText,
  Check, HelpCircle, Database, Loader2, ArrowUpRight, Trash2, Edit2,
  X, ChevronDown, ChevronUp, CheckSquare, Square,
} from "lucide-react";
import { apiFetch } from "../utils/apiFetch";

// ─── Tiny UI atoms ────────────────────────────────────────────────────────────

const Chip = ({ children, className = "" }) => (
  <span className={`text-[10px] uppercase font-bold text-mist bg-overlay/10 border border-overlay/5 px-2 py-1 rounded-md ${className}`}>
    {children}
  </span>
);

const InfoTooltip = ({ text }) => (
  <div className="group relative inline-flex items-center ml-2 align-middle">
    <HelpCircle size={14} className="text-overlay/40 hover:text-overlay/80 transition-colors cursor-help" />
    <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-56 p-3 bg-black/95 border border-overlay/10 rounded-xl text-xs leading-relaxed text-mist normal-case font-normal opacity-0 group-hover:opacity-100 pointer-events-none transition-opacity z-10 shadow-xl text-center">
      {text}
      <div className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-black/95" />
    </div>
  </div>
);

const SectionCard = ({ title, items, text, icon, tooltip, className = "" }) => (
  <div className={`bg-slate rounded-2xl p-6 border border-overlay/5 hover:border-royal-amethyst/20 transition-colors theme-surface ${className}`}>
    <div className="flex items-center gap-2 mb-4 text-soft-violet">
      {icon}
      <h3 className="text-xs uppercase tracking-wider font-bold flex flex-1 items-center">
        {title}{tooltip && <InfoTooltip text={tooltip} />}
      </h3>
    </div>
    {Array.isArray(items) && items.length > 0 ? (
      <ul className="space-y-2">
        {items.map((s, i) => (
          <li key={i} className="text-sm text-mist flex items-start gap-2">
            <span className="mt-1.5 w-1 h-1 rounded-full bg-royal-amethyst flex-shrink-0" />
            <span className="leading-relaxed opacity-90">{s}</span>
          </li>
        ))}
      </ul>
    ) : (
      <div className="text-sm text-soft-violet italic">{text || "No data available"}</div>
    )}
  </div>
);

// ─── Query Builder ─────────────────────────────────────────────────────────────

const PLATFORMS = [
  { value: "linkedin_posts", label: "LinkedIn Posts" },
  { value: "linkedin_profiles", label: "LinkedIn Profiles" },
  { value: "reddit", label: "Reddit" },
  { value: "twitter", label: "Twitter / X" },
  { value: "any", label: "Any Website" },
];

const INTENTS = [
  { value: "open_to_work", label: "Open to Work / Looking for Clients" },
  { value: "hiring", label: "Looking to Hire / Need Help" },
  { value: "recommending", label: "Asking for Recommendations" },
  { value: "showcasing", label: "Showcasing Work / Portfolio" },
];

function buildQuery(platform, intent, keyword, location) {
  const kw = keyword ? ` "${keyword.trim()}"` : "";
  const loc = location ? ` "${location.trim()}"` : "";

  const phrases = {
    open_to_work: '"open to" OR "available for" OR "looking for clients" OR "taking on projects" OR "available for hire" OR "open to work"',
    hiring: '"looking for a" OR "need a" OR "recommend a" OR "hiring a" OR "need help with"',
    recommending: '"recommend" OR "suggestions for" OR "anyone know a" OR "can anyone suggest"',
    showcasing: '"portfolio" OR "my work" OR "check out" OR "just completed" OR "proud to share"',
  };
  const intentPhrase = phrases[intent] || phrases.open_to_work;

  switch (platform) {
    case "linkedin_posts":
      return `site:linkedin.com (inurl:posts OR inurl:pulse) (${intentPhrase})${kw}${loc}`;
    case "linkedin_profiles":
      return `site:linkedin.com/in (${intentPhrase})${kw}${loc}`;
    case "reddit":
      return `site:reddit.com (${intentPhrase})${kw}${loc}`;
    case "twitter":
      return `(site:twitter.com OR site:x.com) (${intentPhrase})${kw}${loc}`;
    default:
      return `(${intentPhrase})${kw}${loc}`;
  }
}

const QueryBuilder = ({ queries, onChange }) => {
  const [rows, setRows] = useState(() =>
    (queries || []).map((q, i) => ({ id: i, raw: q, editing: false }))
  );
  const [builderOpen, setBuilderOpen] = useState(false);
  const [draft, setDraft] = useState({ platform: "linkedin_posts", intent: "open_to_work", keyword: "", location: "" });

  const pushChanges = (next) => {
    setRows(next);
    onChange(next.map((r) => r.raw));
  };

  const updateRaw = (id, value) => {
    pushChanges(rows.map((r) => (r.id === id ? { ...r, raw: value } : r)));
  };

  const deleteRow = (id) => pushChanges(rows.filter((r) => r.id !== id));

  const toggleEdit = (id) => {
    setRows(rows.map((r) => (r.id === id ? { ...r, editing: !r.editing } : r)));
  };

  const addBuilt = () => {
    const q = buildQuery(draft.platform, draft.intent, draft.keyword, draft.location);
    const next = [...rows, { id: Date.now(), raw: q, editing: false }];
    pushChanges(next);
    setDraft({ platform: "linkedin_posts", intent: "open_to_work", keyword: "", location: "" });
    setBuilderOpen(false);
  };

  const preview = buildQuery(draft.platform, draft.intent, draft.keyword, draft.location);

  return (
    <div className="bg-slate rounded-2xl p-6 border border-overlay/5 theme-surface">
      <div className="flex items-center gap-2 mb-4 text-soft-violet">
        <Search size={16} />
        <h3 className="text-xs uppercase tracking-wider font-bold flex flex-1 items-center">
          AI Discovery Paths
          <InfoTooltip text="The exact search queries the scraper will run. Edit freely — each row is one Google search." />
        </h3>
      </div>

      {/* Existing query rows */}
      <div className="space-y-2 mb-3">
        {rows.map((row) => (
          <div key={row.id} className="group flex items-start gap-2">
            <span className="mt-2.5 w-1 h-1 rounded-full bg-royal-amethyst flex-shrink-0" />
            {row.editing ? (
              <input
                className="flex-1 bg-midnight-plum border border-royal-amethyst/40 text-mist text-xs px-3 py-2 rounded-lg focus:outline-none focus:border-royal-amethyst/60 font-mono"
                value={row.raw}
                onChange={(e) => updateRaw(row.id, e.target.value)}
                onBlur={() => toggleEdit(row.id)}
                autoFocus
              />
            ) : (
              <span className="flex-1 text-xs text-mist leading-relaxed opacity-90 pt-1 font-mono break-all">
                {row.raw}
              </span>
            )}
            <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity flex-shrink-0 mt-1">
              <button onClick={() => toggleEdit(row.id)} className="p-1 text-soft-violet hover:text-mist transition-colors">
                <Edit2 size={12} />
              </button>
              <button onClick={() => deleteRow(row.id)} className="p-1 text-soft-violet hover:text-rose-400 transition-colors">
                <Trash2 size={12} />
              </button>
            </div>
          </div>
        ))}
        {rows.length === 0 && (
          <p className="text-xs text-soft-violet italic">No queries yet — build one below.</p>
        )}
      </div>

      {/* Build new query */}
      <div className="border-t border-overlay/5 pt-3">
        <button
          onClick={() => setBuilderOpen(!builderOpen)}
          className="flex items-center gap-2 text-xs text-royal-amethyst hover:text-lilac-mist transition-colors font-semibold"
        >
          <Plus size={14} />
          Build new query
          {builderOpen ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        </button>

        {builderOpen && (
          <div className="mt-3 p-4 bg-midnight-plum border border-overlay/5 rounded-xl space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-[10px] uppercase text-soft-violet font-bold mb-1 block">Platform</label>
                <select
                  value={draft.platform}
                  onChange={(e) => setDraft({ ...draft, platform: e.target.value })}
                  className="w-full bg-midnight-plum border border-overlay/10 text-mist text-xs px-3 py-2 rounded-lg focus:outline-none focus:border-royal-amethyst/60"
                >
                  {PLATFORMS.map((p) => (
                    <option key={p.value} value={p.value} className="bg-slate">{p.label}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-[10px] uppercase text-soft-violet font-bold mb-1 block">Intent Type</label>
                <select
                  value={draft.intent}
                  onChange={(e) => setDraft({ ...draft, intent: e.target.value })}
                  className="w-full bg-midnight-plum border border-overlay/10 text-mist text-xs px-3 py-2 rounded-lg focus:outline-none focus:border-royal-amethyst/60"
                >
                  {INTENTS.map((it) => (
                    <option key={it.value} value={it.value} className="bg-slate">{it.label}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-[10px] uppercase text-soft-violet font-bold mb-1 block">Keyword / Profession</label>
                <input
                  className="w-full bg-midnight-plum border border-overlay/10 text-mist text-xs px-3 py-2 rounded-lg focus:outline-none focus:border-royal-amethyst/60 placeholder-soft-violet/40"
                  placeholder='e.g. photographer, designer'
                  value={draft.keyword}
                  onChange={(e) => setDraft({ ...draft, keyword: e.target.value })}
                />
              </div>
              <div>
                <label className="text-[10px] uppercase text-soft-violet font-bold mb-1 block">Location (optional)</label>
                <input
                  className="w-full bg-midnight-plum border border-overlay/10 text-mist text-xs px-3 py-2 rounded-lg focus:outline-none focus:border-royal-amethyst/60 placeholder-soft-violet/40"
                  placeholder='e.g. New York, London'
                  value={draft.location}
                  onChange={(e) => setDraft({ ...draft, location: e.target.value })}
                />
              </div>
            </div>
            <div className="bg-black/30 rounded-lg p-2">
              <p className="text-[9px] uppercase text-soft-violet font-bold mb-1">Query Preview</p>
              <p className="text-[10px] text-soft-violet font-mono break-all">{preview}</p>
            </div>
            <button
              onClick={addBuilt}
              disabled={!draft.keyword.trim()}
              className="w-full py-2 bg-royal-amethyst hover:bg-royal-amethyst/90 disabled:opacity-40 disabled:cursor-not-allowed text-on-primary text-xs font-semibold rounded-lg transition-colors"
            >
              Add This Query
            </button>
          </div>
        )}
      </div>
    </div>
  );
};

// ─── Lead Review Modal ─────────────────────────────────────────────────────────

const STATUS_TABS = [
  { key: "verified", label: "Verified Email", color: "text-emerald-400" },
  { key: "guessed", label: "Guessed Email", color: "text-amber-400" },
  { key: "needs_email", label: "No Email Found", color: "text-rose-400" },
  { key: "filtered", label: "Filtered Out", color: "text-soft-violet" },
];

// Which review tab a saved candidate belongs in. The AI judge marks results that
// are not buyers as relevant=false; those stay visible but unselected.
export const candidateTab = (c) => {
  if (c.relevant === false) return "filtered";
  if (!c.email) return "needs_email";
  if (c.status_detail === "Guessed" || c.email_verified === false) return "guessed";
  return "verified";
};

const scoreOf = (c) => Math.round(c.intent_score ?? c.score ?? 0);

const LeadReviewModal = ({ leads, campaign, onConfirm, onCancel, loading }) => {
  const [localLeads, setLocalLeads] = useState(() =>
    leads.map((l) => ({
      ...l,
      _tab: candidateTab(l),
      _selected: candidateTab(l) === "verified" || candidateTab(l) === "guessed",
      _emailInput: "",
    }))
  );
  const [activeTab, setActiveTab] = useState(() =>
    STATUS_TABS.find((t) => localLeads.some((l) => l._tab === t.key))?.key || "verified"
  );

  const byTab = Object.fromEntries(STATUS_TABS.map((t) => [t.key, localLeads.filter((l) => l._tab === t.key)]));

  const toggle = (id) =>
    setLocalLeads((prev) => prev.map((l) => (l.id === id ? { ...l, _selected: !l._selected } : l)));

  const setEmail = (id, val) =>
    setLocalLeads((prev) =>
      prev.map((l) => (l.id === id ? { ...l, _emailInput: val, _selected: val.includes("@") } : l))
    );

  const toggleAll = (tab, val) => {
    const ids = new Set(byTab[tab].map((l) => l.id));
    setLocalLeads((prev) => prev.map((l) => (ids.has(l.id) ? { ...l, _selected: val } : l)));
  };

  const usable = (l) => l._selected && (l.email || l._emailInput.includes("@"));
  const selected = localLeads.filter(usable);
  const doConfirm = () => {
    const emails = {};
    selected.forEach((l) => { if (!l.email && l._emailInput) emails[l.id] = l._emailInput.trim(); });
    onConfirm({ candidate_ids: selected.map((l) => l.id), emails });
  };

  const needsInput = (lead) => !lead.email;

  // Portal to <body>: the main column is its own stacking context, so a fixed
  // overlay rendered inside it slides under the sidebar
  return createPortal(
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/80 backdrop-blur-sm p-4">
      <div className="bg-slate border border-overlay/10 rounded-2xl w-full max-w-3xl max-h-[90vh] flex flex-col shadow-2xl theme-surface">

        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-overlay/5">
          <div>
            <h2 className="text-xl font-bold text-mist">Review Discovered Leads</h2>
            <p className="text-sm text-soft-violet mt-0.5">
              {leads.length - byTab.filtered.length} likely buyers out of {leads.length} results for{" "}
              <span className="text-mist font-medium">{campaign?.name}</span>
            </p>
          </div>
          <button onClick={onCancel} aria-label="Close" className="p-2 text-soft-violet hover:text-mist transition-colors rounded-lg hover:bg-overlay/5">
            <X size={20} />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex border-b border-overlay/5 px-6 overflow-x-auto">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.key}
              onClick={() => setActiveTab(tab.key)}
              className={`py-3 px-4 text-xs font-semibold border-b-2 whitespace-nowrap transition-all ${
                activeTab === tab.key
                  ? `border-royal-amethyst ${tab.color}`
                  : "border-transparent text-soft-violet hover:text-mist"
              }`}
            >
              {tab.label} ({byTab[tab.key].length})
            </button>
          ))}
        </div>

        {/* Lead list */}
        <div className="flex-1 overflow-y-auto custom-scrollbar p-4 space-y-2">
          {activeTab === "filtered" && byTab.filtered.length > 0 && (
            <p className="text-xs text-soft-violet px-2 pb-1">
              The AI judged these results not to be buyers (articles, job ads, directories, weak signals). You can still import any of them.
            </p>
          )}
          {byTab[activeTab].length === 0 && (
            <p className="text-center text-soft-violet italic py-8 text-sm">No leads in this category.</p>
          )}

          {byTab[activeTab].length > 0 && (
            <div className="flex items-center justify-between mb-2 px-2">
              <button onClick={() => toggleAll(activeTab, true)} className="text-[10px] text-royal-amethyst hover:text-lilac-mist">
                Select all
              </button>
              <button onClick={() => toggleAll(activeTab, false)} className="text-[10px] text-soft-violet hover:text-mist">
                Deselect all
              </button>
            </div>
          )}

          {byTab[activeTab].map((lead) => (
            <div
              key={lead.id}
              className={`flex items-start gap-3 p-3 rounded-xl border transition-colors cursor-pointer ${
                lead._selected ? "bg-overlay/5 border-overlay/10" : "bg-transparent border-overlay/5 opacity-60"
              }`}
              onClick={() => toggle(lead.id)}
            >
              <span className="mt-0.5 flex-shrink-0 text-soft-violet">
                {lead._selected ? <CheckSquare size={16} className="text-royal-amethyst" /> : <Square size={16} />}
              </span>

              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-sm font-semibold text-mist truncate">{lead.name || lead.company || "Unknown"}</span>
                  {lead.role && (
                    <span className="text-[10px] text-soft-violet bg-overlay/5 px-2 py-0.5 rounded-full">{lead.role}</span>
                  )}
                  {lead.company && lead.name && (
                    <span className="text-[10px] text-soft-violet truncate max-w-[160px]">{lead.company}</span>
                  )}
                  {(lead.source_url || lead.url) && (
                    <a href={lead.source_url || lead.url} target="_blank" rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="text-[10px] text-royal-amethyst hover:text-lilac-mist inline-flex items-center gap-0.5">
                      source <ExternalLink size={10} />
                    </a>
                  )}
                </div>

                {lead.evidence ? (
                  <p className="text-xs text-mist/80 mt-1 italic line-clamp-2">“{lead.evidence}”</p>
                ) : lead.snippet ? (
                  <p className="text-xs text-soft-violet mt-1 line-clamp-2">{lead.snippet}</p>
                ) : null}
                {lead.ai_reasoning && (
                  <p className="text-[11px] text-soft-violet mt-0.5 line-clamp-1">{lead.ai_reasoning}</p>
                )}

                {needsInput(lead) ? (
                  <input
                    className="mt-2 w-full bg-midnight-plum border border-overlay/10 focus:border-royal-amethyst/60 text-mist text-xs px-3 py-1.5 rounded-lg focus:outline-none placeholder-soft-violet/40"
                    placeholder="Enter email manually..."
                    value={lead._emailInput}
                    onClick={(e) => e.stopPropagation()}
                    onChange={(e) => setEmail(lead.id, e.target.value)}
                  />
                ) : (
                  <div className="text-xs text-soft-violet mt-1 truncate">{lead.email}</div>
                )}
              </div>

              <div
                title="Intent score"
                className={`text-lg font-bold flex-shrink-0 ${scoreOf(lead) > 70 ? "text-emerald-400" : scoreOf(lead) > 45 ? "text-amber-400" : "text-rose-400"}`}
              >
                {scoreOf(lead)}
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="p-6 border-t border-overlay/5 flex items-center justify-between gap-4">
          <p className="text-xs text-soft-violet">
            {selected.length} leads selected for import. The rest stay saved here until you run discovery again.
          </p>
          <div className="flex gap-3">
            <button
              onClick={onCancel}
              className="px-5 py-2.5 rounded-xl bg-overlay/5 text-mist hover:bg-overlay/10 border border-overlay/10 transition font-medium text-sm"
            >
              Later
            </button>
            <button
              onClick={doConfirm}
              disabled={selected.length === 0 || loading}
              className="px-6 py-2.5 rounded-xl bg-royal-amethyst hover:bg-royal-amethyst/90 disabled:opacity-40 disabled:cursor-not-allowed text-on-primary font-semibold text-sm transition shadow-lg shadow-royal-amethyst/20 flex items-center gap-2"
            >
              {loading ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
              Import {selected.length} leads
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
};

// ─── Campaign Card ─────────────────────────────────────────────────────────────

const CampaignCard = ({ campaign, favicon, domain, onView, onGenerate, generating }) => {
  const created = campaign.created_at
    ? new Date(campaign.created_at * 1000).toLocaleDateString()
    : "—";
  const chips = (campaign.brief?.services || []).slice(0, 3);

  return (
    <div className="group bg-slate rounded-2xl border border-overlay/5 hover:border-royal-amethyst/40 transition-all duration-300 hover:shadow-2xl hover:shadow-royal-amethyst/10 flex flex-col h-full overflow-hidden theme-surface">
      <div className="p-6 flex-1">
        <div className="flex items-start justify-between mb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-overlay/5 border border-overlay/10 flex items-center justify-center">
              {favicon && favicon !== "/favicon.ico" ? (
                <img src={favicon} alt="" className="w-6 h-6 rounded-md" />
              ) : (
                <Globe size={18} className="text-royal-amethyst" />
              )}
            </div>
            <div>
              <h3 className="text-mist font-bold text-lg leading-tight group-hover:text-lilac-mist transition-colors">{campaign.name || "Untitled"}</h3>
              <a href={campaign.website} target="_blank" rel="noreferrer" className="text-xs text-soft-violet hover:text-mist transition-colors truncate block max-w-[200px] mt-0.5">
                {domain || "No domain"}
              </a>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 mb-4 h-14 content-start">
          {chips.map((s, i) => <Chip key={i}>{s}</Chip>)}
          {campaign.brief?.services?.length > 3 && (
            <span className="text-[10px] text-soft-violet py-1 px-1">+{campaign.brief.services.length - 3}</span>
          )}
        </div>
        <div className="text-xs text-soft-violet pt-4 border-t border-overlay/5">Created on {created}</div>
      </div>
      <div className="p-4 bg-overlay/5 border-t border-overlay/5 flex items-center gap-3">
        <button onClick={onView} className="flex-1 py-2 rounded-lg text-sm font-medium text-mist hover:bg-overlay/10 transition-colors">
          View Details
        </button>
        <button
          onClick={onGenerate}
          disabled={generating}
          className={`flex-1 py-2 rounded-lg text-sm font-semibold flex items-center justify-center gap-2 transition-all ${
            generating
              ? "bg-overlay/10 text-soft-violet cursor-not-allowed"
              : "bg-royal-amethyst text-on-primary hover:bg-royal-amethyst/90 shadow-lg shadow-royal-amethyst/20"
          }`}
        >
          {generating ? "Finding..." : "Find Leads"}
        </button>
      </div>
    </div>
  );
};

// ─── Discovery job helpers ─────────────────────────────────────────────────────

const ACTIVE_JOB_KEY = "connecttr.activeDiscoveryJob";

const BackgroundButton = ({ onClick }) => (
  <button
    onClick={onClick}
    className="absolute bottom-8 left-1/2 -translate-x-1/2 px-5 py-2.5 rounded-xl bg-overlay/10 hover:bg-overlay/20 border border-overlay/10 text-mist text-sm font-medium transition"
  >
    Keep working, results are saved as they come in
  </button>
);

const JobPill = ({ progress, message, name, onClick }) => (
  <button
    onClick={onClick}
    title={message}
    className="fixed bottom-6 right-6 z-50 flex items-center gap-3 pl-4 pr-5 py-3 rounded-2xl bg-slate border border-overlay/10 shadow-2xl text-left theme-surface"
  >
    <Loader2 size={16} className="animate-spin text-royal-amethyst flex-shrink-0" />
    <span>
      <span className="block text-xs font-semibold text-mist">Finding leads for {name}: {Math.round(progress)}%</span>
      <span className="block text-[11px] text-soft-violet max-w-[260px] truncate">{message}</span>
    </span>
  </button>
);

// ─── Main CampaignManager ──────────────────────────────────────────────────────

const CampaignManager = ({ onNavigate = () => {} }) => {
  const [stage, setStage] = useState("list");
  const [campaigns, setCampaigns] = useState([]);
  const [draft, setDraft] = useState(null);
  const [current, setCurrent] = useState(null);
  const [showLoading, setShowLoading] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState("recent");
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [loadingProgress, setLoadingProgress] = useState(0);
  const [loadingMessage, setLoadingMessage] = useState("");
  const [campaignLeads, setCampaignLeads] = useState([]);
  const [loadingCampaignLeads, setLoadingCampaignLeads] = useState(false);

  // Review modal state
  const [reviewData, setReviewData] = useState(null); // { leads, summary, campaign }
  const [confirmLoading, setConfirmLoading] = useState(false);
  const [importResult, setImportResult] = useState(null); // { count, campaign }

  // Query builder state — lives at top level to avoid hook-in-conditional violation
  const [queries, setQueries] = useState([]);
  const [campaignNameInput, setCampaignNameInput] = useState("");
  const nameRef = useRef(null);

  useEffect(() => {
    if (stage === "view" && current) {
      setLoadingCampaignLeads(true);
      apiFetch(`${API}/emailhub/leads`, { credentials: "include" })
        .then((r) => r.ok ? r.json() : [])
        .then((data) => setCampaignLeads(data.filter((l) => l.campaign_id === current.id)))
        .catch(() => {})
        .finally(() => setLoadingCampaignLeads(false));
    }
  }, [stage, current]);

  // Sync query builder + name input whenever the user reaches the review stage with a new draft
  useEffect(() => {
    if (draft?.brief) {
      setQueries(draft.brief.search_queries || []);
      const def = (draft.brief.services && draft.brief.services[0]) || "New Campaign";
      setCampaignNameInput(def);
    }
  }, [draft]);

  const domainFromUrl = (u) => {
    try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; }
  };
  const faviconFor = (u) =>
    u ? `https://www.google.com/s2/favicons?sz=64&domain_url=${encodeURIComponent(u)}` : null;

  const filtered = campaigns
    .filter((c) =>
      (c.name || "").toLowerCase().includes(search.toLowerCase()) ||
      (c.website || "").toLowerCase().includes(search.toLowerCase())
    )
    .sort((a, b) =>
      sortBy === "name"
        ? (a.name || "").localeCompare(b.name || "")
        : (b.created_at || 0) - (a.created_at || 0)
    );

  // Discovery runs as a server-side job (D4). We start it, poll its progress,
  // and remember it in localStorage so a refresh reconnects to it.
  const [activeJob, setActiveJob] = useState(null); // { campaign, job }
  const [pendingReview, setPendingReview] = useState(null); // { count, campaignId }

  const openReview = useCallback(async (campaign, jobId) => {
    const q = jobId ? `?job_id=${encodeURIComponent(jobId)}` : "";
    const r = await apiFetch(`${API}/campaigns/${campaign.id}/candidates${q}`, { credentials: "include" });
    if (!r.ok) throw new Error("Couldn't load the saved results.");
    const data = await r.json();
    if (!data.candidates?.length) {
      setErrorMsg(data.job?.status === "done"
        ? "Discovery finished but found no results. Try broader search queries."
        : "No saved results to review.");
      return;
    }
    setReviewData({ leads: data.candidates, jobId: data.job?.id, campaign });
  }, []);

  const finishJob = useCallback(async (campaign, job) => {
    localStorage.removeItem(ACTIVE_JOB_KEY);
    setActiveJob(null);
    setShowLoading(false);
    setBusyId(null);
    if (job.status === "failed") {
      setErrorMsg(job.error || "Lead discovery failed.");
      return;
    }
    try {
      await openReview(campaign, job.id);
    } catch (e) {
      setErrorMsg(e.message);
    }
  }, [openReview]);

  // Poll the active job until it finishes
  useEffect(() => {
    if (!activeJob) return undefined;
    const { campaign, job } = activeJob;
    setLoadingProgress(job.progress || 0);
    setLoadingMessage(job.step || "Working...");
    if (job.status === "done" || job.status === "failed") {
      finishJob(campaign, job);
      return undefined;
    }
    const t = setTimeout(async () => {
      try {
        const r = await apiFetch(`${API}/campaigns/${campaign.id}/jobs/${job.id}`, { credentials: "include" });
        if (r.status === 404) {
          localStorage.removeItem(ACTIVE_JOB_KEY);
          setActiveJob(null);
          setShowLoading(false);
          return;
        }
        const data = r.ok ? await r.json() : null;
        // Keep polling through brief network or server errors
        setActiveJob((prev) => (prev && prev.job.id === job.id ? { campaign, job: data?.job || { ...job } } : prev));
      } catch {
        setActiveJob((prev) => (prev && prev.job.id === job.id ? { campaign, job: { ...job } } : prev));
      }
    }, 1500);
    return () => clearTimeout(t);
  }, [activeJob, finishJob]);

  const runDiscovery = useCallback(async (c) => {
    setBusyId(c.id);
    setShowLoading(true);
    setLoadingProgress(0);
    setLoadingMessage("Starting lead discovery...");
    setErrorMsg("");
    try {
      const r = await apiFetch(`${API}/campaigns/${c.id}/discover`, { method: "POST", credentials: "include" });
      if (!r.ok) {
        const e = await r.json().catch(() => ({}));
        throw new Error(e.detail || `Discover failed (${r.status})`);
      }
      const { job } = await r.json();
      localStorage.setItem(ACTIVE_JOB_KEY, JSON.stringify({ campaignId: c.id, jobId: job.id }));
      setActiveJob({ campaign: c, job });
    } catch (e) {
      setErrorMsg(e.message || "Lead discovery failed.");
      setShowLoading(false);
      setBusyId(null);
    } finally {
      setBusy(false);
    }
  }, []);

  const confirmImport = async ({ candidate_ids, emails }) => {
    if (!reviewData) return;
    setConfirmLoading(true);
    try {
      const r = await apiFetch(`${API}/campaigns/${reviewData.campaign.id}/confirm`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ candidate_ids, emails, job_id: reviewData.jobId }),
      });
      if (!r.ok) {
        const e = await r.json().catch(() => ({}));
        throw new Error(e.detail || "Import failed");
      }
      const res = await r.json();
      setImportResult({ count: res.imported, campaign: reviewData.campaign });
      setReviewData(null);
      setPendingReview(null);
      setStage("success");
    } catch (e) {
      setErrorMsg(e.message || "Import failed. Try again.");
    } finally {
      setConfirmLoading(false);
    }
  };

  // In the campaign view, offer saved results that were never reviewed
  useEffect(() => {
    if (stage !== "view" || !current) return;
    setPendingReview(null);
    apiFetch(`${API}/campaigns/${current.id}/candidates`, { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.job?.status === "done" && d.candidates?.length) {
          setPendingReview({ count: d.candidates.length, campaignId: current.id });
        }
      })
      .catch(() => {});
  }, [stage, current]);

  useEffect(() => {
    apiFetch(`${API}/campaigns`, { credentials: "include" })
      .then((r) => r.ok ? r.json() : [])
      .then((data) => {
        const list = Array.isArray(data) ? data : [];
        setCampaigns(list);
        // Reconnect to a discovery job started before a refresh
        let saved = null;
        try { saved = JSON.parse(localStorage.getItem(ACTIVE_JOB_KEY) || "null"); } catch { saved = null; }
        const camp = saved && list.find((c) => c.id === saved.campaignId);
        if (!camp) { localStorage.removeItem(ACTIVE_JOB_KEY); return; }
        apiFetch(`${API}/campaigns/${camp.id}/jobs/${saved.jobId}`, { credentials: "include" })
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => {
            if (!d?.job) { localStorage.removeItem(ACTIVE_JOB_KEY); return; }
            setBusyId(camp.id);
            setActiveJob({ campaign: camp, job: d.job });
          })
          .catch(() => {});
      })
      .catch(() => setCampaigns([]));
  }, []);

  const startFlow = () => { setDraft(null); setStage("collect"); };

  const handleWebsiteNext = (payload) => {
    if (payload.step === "brief_ready" && payload.brief) {
      setDraft({ website: payload.website || "", brief: payload.brief });
      setStage("review");
    } else {
      setDraft({ website: payload.website || "", brief: null });
      setStage("fallback");
    }
  };

  const saveCampaign = async (name, brief) => {
    const website = draft?.website || null;
    try {
      const res = await apiFetch(`${API}/campaigns`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ name, website, brief }),
      });
      if (!res.ok) throw new Error("Failed to save");
      const saved = await res.json();
      setCampaigns((prev) => [saved, ...prev]);
      setCurrent(saved);
      setStage("view");
    } catch {
      alert("Failed to save campaign. Please try again.");
    }
  };

  // ── Sub-screens ────────────────────────────────────────────────────────────

  if (stage === "collect") return <StartNewCampaign onNext={handleWebsiteNext} />;

  if (stage === "fallback") {
    return (
      <EnterKeywords
        website={draft?.website}
        onBack={() => setStage("collect")}
        onReady={({ brief }) => {
          setDraft({ website: draft?.website || "", brief });
          setStage("review");
        }}
      />
    );
  }

  if (stage === "review") {
    const brief = draft?.brief || {};
    const nameDefault = (brief.services && brief.services[0]) || "New Campaign";

    const handleSave = () => {
      saveCampaign(campaignNameInput || nameDefault, { ...brief, search_queries: queries });
    };

    return (
      <div className="p-8 max-w-7xl mx-auto min-h-screen animate-in fade-in duration-300">
        <button className="text-sm text-soft-violet hover:text-mist mb-6 flex items-center gap-2 transition-colors" onClick={() => setStage("collect")}>
          <ArrowRight size={14} className="rotate-180" /> Back
        </button>

        <div className="flex flex-col md:flex-row gap-6 items-start justify-between mb-8">
          <div>
            <h2 className="text-3xl font-bold text-mist mb-2">Review Campaign Brief</h2>
            <div className="text-mist opacity-70">Website: <span className="text-mist font-medium">{draft?.website || "—"}</span></div>
          </div>
          <div className="w-full md:w-auto bg-slate p-1 rounded-xl border border-overlay/10 flex items-center gap-2 theme-surface">
            <input
              className="bg-transparent border-none text-mist px-4 py-2 w-full md:w-64 focus:ring-0 placeholder:text-soft-violet"
              value={campaignNameInput}
              onChange={(e) => setCampaignNameInput(e.target.value)}
              placeholder="Name your campaign..."
              onKeyDown={(e) => e.key === "Enter" && handleSave()}
            />
            <button
              className="bg-royal-amethyst text-on-primary px-6 py-2 rounded-lg font-semibold hover:bg-royal-amethyst/90 whitespace-nowrap transition-colors"
              onClick={handleSave}
            >
              Save & Create
            </button>
          </div>
        </div>

        <div className="grid md:grid-cols-3 gap-6 mb-6">
          <SectionCard title="Target Audience (ICP)" text={brief.icp_summary} icon={<FileText size={16} />}
            tooltip="Ideal Customer Profile — who has the problem your product solves."
            className="md:col-span-2" />
          <SectionCard title="Identified Offerings" items={brief.services} icon={<Activity size={16} />}
            tooltip="Core products or services our AI identified from the website." />
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-6 mb-6">
          <SectionCard title="Buying Signals" items={brief.lead_signals} icon={<Check size={16} />}
            tooltip="Intent markers people use on social channels when they need your service." />
          {/* Editable query builder in place of static list */}
          <div className="lg:col-span-2">
            <QueryBuilder queries={queries} onChange={setQueries} />
          </div>
          <SectionCard title="Messaging Angles" items={brief.outreach_angles} icon={<ExternalLink size={16} />}
            tooltip="Suggestions for how the AI Email Writer will draft outbound campaigns." />
        </div>

        <div className="mt-8 text-center">
          <button className="text-soft-violet hover:text-mist underline decoration-overlay/20 hover:decoration-mist transition-all text-sm" onClick={() => setStage("fallback")}>
            Results look wrong? Describe it manually instead.
          </button>
        </div>
      </div>
    );
  }

  if (stage === "view" && current) {
    const brief = current.brief || {};
    const domain = domainFromUrl(current.website || "");
    const favicon = faviconFor(current.website);

    return (
      <div className="p-8 space-y-8 animate-in fade-in duration-300">
        <button className="text-sm text-soft-violet hover:text-mist flex items-center gap-2 transition-colors" onClick={() => setStage("list")}>
          <ArrowRight size={14} className="rotate-180" /> Back to Campaigns
        </button>

        {errorMsg && (
          <div className="p-4 bg-rose-500/10 border border-rose-500/20 rounded-xl flex items-start justify-between">
            <div className="text-rose-400 text-sm font-medium">{errorMsg}</div>
            <button onClick={() => setErrorMsg("")} className="text-soft-violet hover:text-mist">✕</button>
          </div>
        )}

        {/* Review modal (rendered on top of view stage) */}
        {reviewData && (
          <LeadReviewModal
            leads={reviewData.leads}
            campaign={reviewData.campaign}
            loading={confirmLoading}
            onConfirm={confirmImport}
            onCancel={() => setReviewData(null)}
          />
        )}

        {showLoading && (
          <div className="fixed inset-0 z-[10000] pointer-events-auto">
            <LoadingScreen progress={loadingProgress} message={loadingMessage} />
            {activeJob && <BackgroundButton onClick={() => setShowLoading(false)} />}
          </div>
        )}
        {activeJob && !showLoading && (
          <JobPill progress={loadingProgress} message={loadingMessage} name={activeJob.campaign.name} onClick={() => setShowLoading(true)} />
        )}

        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-6 bg-slate p-6 rounded-2xl border border-overlay/5 shadow-2xl theme-surface">
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-2xl bg-overlay/5 border border-overlay/10 flex items-center justify-center">
              {favicon ? <img src={favicon} alt="" className="w-8 h-8 rounded-md" /> : <Globe className="text-royal-amethyst" size={32} />}
            </div>
            <div>
              <h2 className="text-3xl text-mist font-bold">{current.name}</h2>
              <div className="text-sm text-mist mt-1 flex items-center gap-2">
                <Globe size={12} className="text-soft-violet" />
                {current.website ? (
                  <a href={current.website} target="_blank" rel="noreferrer" className="hover:text-mist transition-colors hover:underline">{domain}</a>
                ) : <span className="opacity-50">No website linked</span>}
              </div>
            </div>
          </div>
          <div className="flex gap-3">
            <button onClick={() => setStage("fallback")} className="px-5 py-3 rounded-xl bg-overlay/5 text-mist hover:bg-overlay/10 border border-overlay/10 transition font-medium">
              Edit Brief
            </button>
            {pendingReview?.campaignId === current.id && (
              <button
                onClick={() => openReview(current).catch((e) => setErrorMsg(e.message))}
                className="px-5 py-3 rounded-xl bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20 border border-emerald-500/20 transition font-medium"
              >
                Review {pendingReview.count} saved results
              </button>
            )}
            <button
              onClick={() => { setBusy(true); runDiscovery(current); }}
              disabled={busy || busyId === current.id}
              className={`px-6 py-3 rounded-xl transition font-bold shadow-lg shadow-royal-amethyst/20 flex items-center gap-2 ${busy || busyId === current.id ? "bg-overlay/10 text-soft-violet" : "bg-royal-amethyst text-on-primary hover:bg-royal-amethyst/90"}`}
            >
              {busy || busyId === current.id ? "Finding leads…" : "Find More Leads"}
              {!(busy || busyId === current.id) && <ArrowRight size={18} />}
            </button>
          </div>
        </div>

        <div className="grid md:grid-cols-3 gap-6 mb-6">
          <SectionCard title="Target Audience (ICP)" text={brief.icp_summary} icon={<FileText size={16} />}
            tooltip="Ideal Customer Profile." className="md:col-span-2" />
          <SectionCard title="Identified Offerings" items={brief.services} icon={<Activity size={16} />} />
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-6">
          <SectionCard title="Buying Signals" items={brief.lead_signals} icon={<Check size={16} />} />
          <SectionCard title="AI Discovery Paths" items={brief.search_queries} icon={<Search size={16} />}
            tooltip="The search queries that ran to find these leads." />
          <SectionCard title="Platform Filters" items={brief.exclude_domains}
            text={brief.exclude_domains?.length ? undefined : "Standard exclusions applied"} icon={<Globe size={16} />} />
          <SectionCard title="Messaging Angles" items={brief.outreach_angles} icon={<ExternalLink size={16} />} />
        </div>

        <div className="bg-slate rounded-2xl p-6 shadow-xl border border-overlay/5 mt-8 theme-surface">
          <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-6 gap-4">
            <div>
              <h3 className="text-xl font-bold text-mist flex items-center gap-2">
                <Database size={20} className="text-royal-amethyst" />
                Discovered Leads Repository
              </h3>
              <p className="text-sm text-soft-violet mt-1">Review AI match reasons and initiate outreach for this campaign.</p>
            </div>
          </div>

          <div className="overflow-x-auto custom-scrollbar rounded-xl border border-overlay/5 bg-midnight-plum/20">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-overlay/10 text-xs uppercase tracking-wider text-soft-violet bg-midnight-plum/50">
                  <th className="py-4 pl-6 pr-4 font-semibold w-1/4">Contact & Role</th>
                  <th className="py-4 pr-4 font-semibold">Score</th>
                  <th className="py-4 pr-4 font-semibold w-2/5">Match Signals</th>
                  <th className="py-4 pr-6 font-semibold text-right">Action</th>
                </tr>
              </thead>
              <tbody className="text-sm align-top">
                {loadingCampaignLeads ? (
                  <tr><td colSpan="4" className="py-12 text-center text-soft-violet">
                    <Loader2 size={24} className="animate-spin text-royal-amethyst mx-auto mb-2" />
                    Loading leads...
                  </td></tr>
                ) : campaignLeads.length === 0 ? (
                  <tr><td colSpan="4" className="py-12 text-center text-soft-violet italic">
                    No leads yet. Click "Find More Leads" above.
                  </td></tr>
                ) : (
                  campaignLeads.map((lead) => (
                    <tr key={lead.id} className="border-b border-overlay/5 hover:bg-overlay/5 transition-colors group">
                      <td className="py-5 pl-6 pr-4">
                        <div className="font-semibold text-mist group-hover:text-lilac-mist transition-colors">{lead.name}</div>
                        <div className="text-[11px] text-soft-violet flex items-center gap-1 mt-1 truncate max-w-[200px]">
                          <span className="truncate">{lead.role || "Target Persona"}</span>
                          {lead.company && <><span className="w-1 h-1 rounded-full bg-overlay/20 flex-shrink-0" /><span className="truncate">{lead.company}</span></>}
                        </div>
                        {lead.status === "Guessed" && (
                          <div className="text-[9px] bg-amber-500/20 text-amber-400 mt-1 uppercase px-1 rounded-sm inline-block font-semibold">Guessed Email</div>
                        )}
                      </td>
                      <td className="py-5 pr-4">
                        <span className={`text-lg font-bold ${lead.score > 75 ? "text-emerald-400" : lead.score > 50 ? "text-amber-400" : "text-rose-400"}`}>
                          {lead.score}
                        </span>
                      </td>
                      <td className="py-5 pr-4">
                        <div className="flex flex-wrap gap-1.5">
                          {(lead.match_reasons || []).map((r, i) => (
                            <span key={i} className="px-2 py-1 bg-royal-amethyst/10 border border-royal-amethyst/20 text-lilac-mist rounded text-[10px] uppercase font-bold tracking-wide shadow-sm">{r}</span>
                          ))}
                          {(!lead.match_reasons || lead.match_reasons.length === 0) && (
                            <span className="text-xs text-soft-violet italic">No signals mapped.</span>
                          )}
                        </div>
                      </td>
                      <td className="py-5 pr-6 text-right align-middle">
                        <button
                          onClick={() => { localStorage.setItem("active_lead_draft_id", lead.id); onNavigate("emailhub"); }}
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

  if (stage === "success" && importResult) {
    const { count, campaign } = importResult;
    return (
      <div className="p-8 max-w-4xl mx-auto min-h-[80vh] flex flex-col items-center justify-center animate-in fade-in zoom-in duration-300">
        <div className="bg-slate rounded-3xl border border-overlay/5 p-10 w-full shadow-2xl backdrop-blur-sm text-center theme-surface">
          <div className="w-20 h-20 bg-green-500/10 rounded-full flex items-center justify-center mx-auto mb-6 border border-green-500/20">
            <Check size={40} className="text-green-400" />
          </div>
          <h2 className="text-4xl font-bold text-mist mb-2">Import Complete!</h2>
          <p className="text-mist mb-8 text-lg">
            <span className="text-mist font-bold">{count} leads</span> imported to <span className="text-mist font-bold">{campaign?.name}</span>.
          </p>
          <div className="flex flex-col sm:flex-row gap-4 justify-center mt-8">
            <button
              onClick={() => { setImportResult(null); setStage("list"); }}
              className="px-6 py-3 rounded-xl bg-overlay/5 text-mist hover:bg-overlay/10 border border-overlay/10 transition font-medium"
            >
              Back to Campaigns
            </button>
            <button
              onClick={() => onNavigate && onNavigate("emailhub")}
              className="px-8 py-3 rounded-xl text-on-primary font-bold bg-royal-amethyst hover:bg-royal-amethyst/90 transition shadow-lg shadow-royal-amethyst/20 flex items-center justify-center gap-2"
            >
              Go to Email Hub <ArrowRight size={18} />
            </button>
          </div>
        </div>
      </div>
    );
  }

  // ── Campaign list ──────────────────────────────────────────────────────────
  return (
    <div className="p-8 space-y-8 animate-in fade-in duration-300">
      {errorMsg && (
        <div className="mb-4 p-4 bg-rose-500/10 border border-rose-500/20 rounded-xl flex items-start justify-between">
          <div className="text-rose-400 text-sm font-medium">{errorMsg}</div>
          <button onClick={() => setErrorMsg("")} className="text-soft-violet hover:text-mist">✕</button>
        </div>
      )}

      {/* Review modal can also appear from the list stage */}
      {reviewData && (
        <LeadReviewModal
          leads={reviewData.leads}
          campaign={reviewData.campaign}
          loading={confirmLoading}
          onConfirm={confirmImport}
          onCancel={() => setReviewData(null)}
        />
      )}

      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-6">
        <div>
          <div className="text-soft-violet text-sm font-semibold uppercase tracking-wider mb-1">Overview</div>
          <h2 className="text-3xl text-mist font-bold">All Campaigns</h2>
        </div>
        <div className="flex flex-col md:flex-row gap-3 md:items-center bg-slate/50 p-1.5 rounded-2xl border border-overlay/5">
          <div className="relative group">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-soft-violet group-focus-within:text-royal-amethyst transition-colors" size={16} />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search..."
              className="bg-transparent text-mist pl-10 pr-4 py-2 w-full md:w-64 placeholder:text-soft-violet focus:outline-none" />
          </div>
          <div className="h-6 w-px bg-overlay/10 mx-1 hidden md:block" />
          <select value={sortBy} onChange={(e) => setSortBy(e.target.value)}
            className="bg-transparent text-mist py-2 pl-2 pr-8 text-sm focus:outline-none cursor-pointer hover:text-mist">
            <option value="recent" className="bg-slate text-mist">Recent</option>
            <option value="name" className="bg-slate text-mist">Name</option>
          </select>
          <button onClick={startFlow}
            className="bg-royal-amethyst text-on-primary font-semibold px-5 py-2 rounded-xl hover:bg-royal-amethyst/90 transition shadow-lg shadow-royal-amethyst/20 flex items-center gap-2">
            <Plus size={18} /><span>New Campaign</span>
          </button>
        </div>
      </div>

      {showLoading && (
        <div className="fixed inset-0 z-50">
          <LoadingScreen progress={loadingProgress} message={loadingMessage} />
          {activeJob && <BackgroundButton onClick={() => setShowLoading(false)} />}
        </div>
      )}
      {activeJob && !showLoading && (
        <JobPill progress={loadingProgress} message={loadingMessage} name={activeJob.campaign.name} onClick={() => setShowLoading(true)} />
      )}

      {filtered.length === 0 ? (
        <div className="text-soft-violet bg-slate border-dashed border-2 border-overlay/10 rounded-2xl p-16 text-center flex flex-col items-center gap-4 theme-surface">
          <div className="w-16 h-16 rounded-full bg-overlay/5 flex items-center justify-center mb-2">
            <Search className="text-soft-violet/40" size={32} />
          </div>
          <p>No campaigns found.</p>
          <button onClick={startFlow} className="text-mist font-semibold hover:underline">Create your first campaign</button>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-6">
          {filtered.map((c) => (
            <CampaignCard
              key={c.id}
              campaign={c}
              favicon={faviconFor(c.website)}
              domain={domainFromUrl(c.website || "")}
              onView={() => { setCurrent(c); setStage("view"); }}
              onGenerate={() => runDiscovery(c)}
              generating={busyId === c.id}
            />
          ))}
        </div>
      )}
    </div>
  );
};

export default CampaignManager;
