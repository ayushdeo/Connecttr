import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";

const headingOf = (el) => (el.matches("section") && el.querySelector("h1, h2")) || el;

// Following a link inside the site replaces the page without a browser load, so
// by default the keyboard focus is lost and screen readers say nothing. This does
// what a page load would: go to the top (or the linked section) and put focus on
// its heading, which also reads it out. Rendered after <Routes>, so the new page
// is already in the document.
export default function PageArrival() {
  const location = useLocation();
  const last = useRef(null);

  useEffect(() => {
    const from = last.current;
    if (from === location) return; // StrictMode runs effects twice
    last.current = location;
    if (!document.querySelector(".site")) return; // the signed-in app keeps focus in its sidebar

    const section = location.hash && document.getElementById(location.hash.slice(1));
    const samePage = from?.pathname === location.pathname;
    // glide only within a page; index.css turns that off for reduced motion
    if (section) section.scrollIntoView({ behavior: samePage ? "auto" : "instant" });
    else if (from) window.scrollTo({ top: 0, left: 0, behavior: "instant" });
    if (!from) return; // first load: the browser handles focus

    const target = section ? headingOf(section) : document.querySelector(".site main h1");
    if (!target) return;
    if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
  }, [location]);

  return null;
}
