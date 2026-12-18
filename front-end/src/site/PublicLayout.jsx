import React, { useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { Menu, X, Sun, Moon } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { SITE } from "./siteConfig";
import "./site.css";

/** Sets the tab title and meta description for a public page. */
export function usePageMeta(title, description) {
  useEffect(() => {
    document.title = title ? `${title} · ${SITE.name}` : `${SITE.name} — outbound for B2B service firms`;
    const meta = document.querySelector('meta[name="description"]');
    if (meta && description) meta.setAttribute("content", description);
  }, [title, description]);
}

const NAV = [
  ["How it works", "/#how-it-works"],
  ["Safeguards", "/#safeguards"],
  ["Pricing", "/pricing"],
  ["Security", "/security"],
];

const FOOTER = [
  ["Product", [["How it works", "/#how-it-works"], ["Pricing", "/pricing"], ["Request access", "/contact?topic=access"], ["Sign in", "/login"]]],
  ["Trust", [["Security", "/security"], ["Privacy policy", "/privacy"], ["Cookies", "/cookies"], ["Accessibility", "/accessibility"]]],
  ["Terms", [["Terms of service", "/terms"], ["Acceptable use", "/acceptable-use"], ["Contact", "/contact"]]],
];

function NavItem({ to, children, onClick }) {
  if (to.startsWith("/#")) {
    return <a href={to} onClick={onClick} className="no-underline" style={{ color: "var(--s-ink)" }}>{children}</a>;
  }
  return (
    <NavLink to={to} onClick={onClick} className="no-underline"
      style={({ isActive }) => ({ color: "var(--s-ink)", textDecoration: isActive ? "underline" : "none" })}>
      {children}
    </NavLink>
  );
}

export default function PublicLayout({ children }) {
  const { user } = useAuth();
  const { theme, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  const { pathname, hash } = useLocation();
  const menuButton = useRef(null);

  // Close the mobile menu on navigation; land on the hash target or the top
  useEffect(() => {
    setOpen(false);
    if (hash) {
      const el = document.getElementById(hash.slice(1));
      if (el) { el.scrollIntoView(); return; }
    }
    window.scrollTo(0, 0);
  }, [pathname, hash]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => { if (e.key === "Escape") { setOpen(false); menuButton.current?.focus(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="site">
      <a href="#main" className="skip">Skip to content</a>

      <header className="border-b rule" style={{ background: "var(--s-paper)" }}>
        <div className="wrap flex items-center justify-between gap-6" style={{ height: 64 }}>
          <Link to="/" className="flex items-center gap-2 no-underline" style={{ color: "var(--s-ink)" }}>
            <span aria-hidden="true" className="mono flex items-center justify-center"
              style={{ width: 28, height: 28, borderRadius: 5, background: "var(--s-ink)", color: "var(--s-paper)", fontSize: 15, fontWeight: 500 }}>c</span>
            <span className="font-semibold tracking-tight" style={{ fontSize: 17 }}>{SITE.name}</span>
          </Link>

          <nav aria-label="Main" className="hidden md:block">
            <ul className="flex items-center gap-7 text-[0.95rem]">
              {NAV.map(([label, to]) => <li key={to}><NavItem to={to}>{label}</NavItem></li>)}
            </ul>
          </nav>

          <div className="hidden md:flex items-center gap-3">
            {user ? (
              <Link to="/dashboard" className="btn btn-primary">Open app</Link>
            ) : (
              <>
                <Link to="/login" className="no-underline" style={{ color: "var(--s-ink)", fontSize: ".95rem" }}>Sign in</Link>
                <Link to="/contact?topic=access" className="btn btn-primary">Request access</Link>
              </>
            )}
          </div>

          <div className="md:hidden">
          <button ref={menuButton} type="button" className="btn btn-quiet" style={{ padding: ".5rem" }}
            aria-expanded={open} aria-controls="mobile-menu" onClick={() => setOpen(o => !o)}>
            {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
            <span className="sr-only">{open ? "Close menu" : "Open menu"}</span>
          </button>
          </div>
        </div>

        {open && (
          <nav id="mobile-menu" aria-label="Main" className="md:hidden border-t rule">
            <ul className="wrap py-3 flex flex-col">
              {NAV.map(([label, to]) => (
                <li key={to}><NavItem to={to} onClick={() => setOpen(false)}><span className="block py-3">{label}</span></NavItem></li>
              ))}
              <li className="pt-3 flex flex-col gap-2">
                {user ? <Link to="/dashboard" className="btn btn-primary justify-center">Open app</Link> : (
                  <>
                    <Link to="/contact?topic=access" className="btn btn-primary justify-center">Request access</Link>
                    <Link to="/login" className="btn btn-quiet justify-center">Sign in</Link>
                  </>
                )}
              </li>
            </ul>
          </nav>
        )}
      </header>

      <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">{children}</main>

      <footer className="border-t rule mt-16" style={{ background: "var(--s-paper-2)" }}>
        <div className="wrap py-12 grid gap-10 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <p className="font-semibold">{SITE.name}</p>
            <p className="muted text-[0.92rem] mt-2 max-w-xs">
              Prospecting and outreach for B2B service firms. In {SITE.access}.
            </p>
          </div>
          {FOOTER.map(([heading, links]) => (
            <div key={heading}>
              <h2 className="eyebrow mb-3">{heading}</h2>
              <ul className="flex flex-col gap-2 text-[0.95rem]">
                {links.map(([label, to]) => (
                  <li key={label}>{to.startsWith("/#") ? <a href={to}>{label}</a> : <Link to={to}>{label}</Link>}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <div className="wrap pb-8 flex flex-wrap items-center justify-between gap-4 text-[0.88rem] muted">
          <p>© {new Date().getFullYear()} {SITE.legalName || SITE.name}</p>
          <button type="button" onClick={toggle} className="btn btn-quiet" style={{ minHeight: 36, padding: ".35rem .75rem", fontWeight: 500 }}>
            {theme === "dark" ? <Sun size={15} aria-hidden="true" /> : <Moon size={15} aria-hidden="true" />}
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </button>
        </div>
      </footer>
    </div>
  );
}
