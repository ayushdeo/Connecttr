import React, { useEffect, useState } from "react";
import api from "../utils/api";

// Messages from the public contact form, for the people who run Connecttr
// (BOOTSTRAP_ADMIN_EMAILS on the server; app/api/site_admin.py decides).

const TOPICS = {
  access: "Early access", sales: "Sales", support: "Support", privacy: "Privacy request",
  security: "Security report", investor: "Investor", other: "Other",
};
const when = t => new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const button = "shrink-0 whitespace-nowrap px-3 py-2 rounded-lg text-sm font-semibold border border-overlay/20 text-mist hover:bg-overlay/5 disabled:opacity-50";

export default function ContactMessages() {
  const [rows, setRows] = useState(null);
  const [showDone, setShowDone] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/site-admin/contact-requests").then(r => setRows(r.data))
      .catch(() => setError("Could not load messages. Reload the page to try again."));
  }, []);

  const setStatus = async (row, status) => {
    setBusy(row.id); setError("");
    try {
      await api.patch(`/site-admin/contact-requests/${row.id}`, { status });
      setRows(all => all.map(r => r.id === row.id ? { ...r, status } : r));
    } catch {
      setError("That didn't save. Please try again.");
    } finally {
      setBusy("");
    }
  };

  const open = (rows || []).filter(r => r.status !== "done");
  const shown = showDone ? rows || [] : open;
  const doneCount = (rows || []).length - open.length;

  return (
    <div className="p-8 text-mist font-sans w-full max-w-3xl mx-auto">
      <h1 className="text-3xl font-bold mb-2">Messages</h1>
      <p className="text-soft-violet">
        Sent through the contact form on the website. Nothing is emailed to you, so check here. Messages are deleted after 12 months.
      </p>
      {error && <p role="alert" className="text-sm text-rose-400 mt-4">{error}</p>}
      {!rows && !error && <p className="text-soft-violet mt-8">Loading…</p>}
      {rows && (
        <>
          <div className="flex items-center justify-between gap-4 mt-8">
            <p role="status" className="font-semibold">{open.length === 0 ? "No messages waiting" : `${open.length} waiting for an answer`}</p>
            {doneCount > 0 && (
              <button type="button" className={button} aria-pressed={showDone} onClick={() => setShowDone(v => !v)}>
                {showDone ? "Hide answered" : `Show answered (${doneCount})`}
              </button>
            )}
          </div>
          <ul className="mt-4">
            {shown.map(r => (
              <li key={r.id} className="py-5 border-t border-overlay/10">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <h2 className="font-bold break-words">{r.name}{r.company && `, ${r.company}`}</h2>
                    <p className="text-sm text-soft-violet mt-0.5 break-words">
                      {TOPICS[r.topic] || r.topic}, {when(r.created_at)}{r.status === "done" && ", answered"}
                    </p>
                  </div>
                  <button type="button" className={button} disabled={busy === r.id}
                    aria-label={`Mark message from ${r.name} as ${r.status === "done" ? "waiting" : "answered"}`}
                    onClick={() => setStatus(r, r.status === "done" ? "new" : "done")}>
                    {r.status === "done" ? "Mark as waiting" : "Mark as answered"}
                  </button>
                </div>
                <p className="mt-3 whitespace-pre-wrap break-words leading-relaxed">{r.message}</p>
                <p className="mt-3 text-sm break-words">
                  <a className="underline" href={`mailto:${r.email.split("@").map(encodeURIComponent).join("@")}`}>{r.email}</a>
                  {/* typed by a stranger: shown as text, never as a link */}
                  {r.company_url && <span className="text-soft-violet ml-4">{r.company_url}</span>}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
