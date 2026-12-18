import React from "react";
import { Link } from "react-router-dom";
import PublicLayout, { usePageMeta } from "./PublicLayout";
import { useAuth } from "../context/AuthContext";

function Status({ code, title, children }) {
  return (
    <PublicLayout>
      <div className="prose-wrap pt-20 pb-10">
        <p className="mono muted">{code}</p>
        <h1 className="serif mt-2" style={{ fontSize: "clamp(2rem, 4vw, 2.6rem)", lineHeight: 1.1 }}>{title}</h1>
        <div className="mt-5 space-y-4">{children}</div>
      </div>
    </PublicLayout>
  );
}

export function NotFound() {
  usePageMeta("Page not found");
  const { user } = useAuth();
  return (
    <Status code="404" title="There's no page here">
      <p>The link may be old or mistyped. Pages from the earlier version of this site (features, about, careers, changelog) have been folded into the home page.</p>
      <p className="flex flex-wrap gap-3 pt-2">
        <Link to="/" className="btn btn-quiet">Home page</Link>
        {user && <Link to="/dashboard" className="btn btn-primary">Open app</Link>}
      </p>
    </Status>
  );
}

export function Forbidden() {
  usePageMeta("No access");
  return (
    <Status code="403" title="You don't have access to this">
      <p>
        Either your account isn't part of an organization yet, or your role can't open this page. Connecttr is invite-only:
        ask an owner or admin of your organization to invite you, or change your role.
      </p>
      <p className="flex flex-wrap gap-3 pt-2">
        <Link to="/contact?topic=support" className="btn btn-quiet">Contact us</Link>
        <Link to="/" className="btn btn-quiet">Home page</Link>
      </p>
    </Status>
  );
}

/** Shown by ErrorBoundary when a screen crashes. No technical detail is shown. */
export function CrashPage() {
  return (
    <Status code="Error" title="Something went wrong on this page">
      <p>Your data is safe; nothing was lost. Reloading usually fixes it. If it keeps happening, tell us what you were doing.</p>
      <p className="flex flex-wrap gap-3 pt-2">
        <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>Reload the page</button>
        <a href="/" className="btn btn-quiet">Home page</a>
        <a href="/contact?topic=support" className="btn btn-quiet">Report it</a>
      </p>
    </Status>
  );
}
