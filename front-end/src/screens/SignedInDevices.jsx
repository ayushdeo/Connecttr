import React, { useEffect, useState } from "react";
import { MonitorSmartphone } from "lucide-react";
import api from "../utils/api";

// Where this account is signed in, and ending any of it (app/api/auth.py, /auth/sessions).

export function describeBrowser(ua) {
  const has = s => ua.includes(s);
  const browser = has("Edg/") ? "Edge" : has("OPR/") ? "Opera" : has("Firefox/") ? "Firefox"
    : has("Chrome/") || has("CriOS/") ? "Chrome" : has("Safari/") ? "Safari" : "";
  const system = has("iPhone") ? "iPhone" : has("iPad") ? "iPad" : has("Android") ? "Android"
    : has("Windows") ? "Windows" : has("Mac OS X") ? "Mac" : has("Linux") ? "Linux" : "";
  return browser && system ? `${browser} on ${system}` : browser || system || "Unknown browser";
}

const when = iso => iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "unknown";
const button = "shrink-0 whitespace-nowrap px-3 py-2 rounded-lg text-sm font-semibold border border-overlay/20 text-mist hover:bg-overlay/5 disabled:opacity-50";

export default function SignedInDevices() {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = () => api.get("/auth/sessions").then(r => setRows(r.data));
  useEffect(() => { load().catch(() => setError("Could not load your sessions. Reload the page to try again.")); }, []);

  const run = async (call, done) => {
    setBusy(true); setError(""); setNote("");
    try {
      await call();
      await load();
      setNote(done);
    } catch {
      setError("That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const others = (rows || []).filter(r => !r.current);

  return (
    <div className="p-5">
      <h4 className="font-bold text-mist flex items-center gap-2"><MonitorSmartphone size={18} aria-hidden="true" /> Where you're signed in</h4>
      <p className="text-sm text-soft-violet mt-1">
        Don't recognize one? Sign it out, then check your Google account's security. Connecttr has no password of its own:
        turn on 2-Step Verification in Google to protect this account.
      </p>
      {error && <p role="alert" className="text-sm text-rose-400 mt-3">{error}</p>}
      <p role="status" className={note ? "text-sm text-mist mt-3" : "sr-only"}>{note}</p>
      {!rows && !error && <p className="text-sm text-soft-violet mt-3">Loading…</p>}
      {rows && (
        <ul className="mt-3">
          {rows.map(r => {
            const name = describeBrowser(r.user_agent);
            return (
              <li key={r.id} className="flex items-center justify-between gap-4 py-3 border-t border-overlay/10">
                <div className="min-w-0">
                  <p className="text-mist font-medium">{name}{r.current && " (this browser)"}</p>
                  <p className="text-xs text-soft-violet mt-0.5">
                    Signed in {when(r.created_at)}{r.ip ? ` from ${r.ip}` : ""}. Last active {when(r.last_used_at)}.
                  </p>
                </div>
                {!r.current && (
                  <button type="button" className={button} disabled={busy}
                    aria-label={`Sign out ${name}, signed in ${when(r.created_at)}`}
                    onClick={() => run(() => api.delete(`/auth/sessions/${r.id}`), `${name} is signed out.`)}>
                    Sign out
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {others.length > 1 && (
        <button type="button" className={`${button} mt-3`} disabled={busy}
          onClick={() => run(() => api.post("/auth/sessions/end-others"), "Every other browser is signed out.")}>
          Sign out everywhere else
        </button>
      )}
    </div>
  );
}
