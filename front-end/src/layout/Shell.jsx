import React, { useState, useEffect, useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { BRAND } from "../brand";
import DashboardHome from "../screens/DashboardHome";
import CampaignManager from "../screens/CampaignManager";
import AnalyticsDashboard from "../screens/AnalyticsDashboard";
import SettingsPanel from "../screens/SettingsPanel";
import OrganizationSettings from "../screens/OrganizationSettings";
import ContactMessages from "../screens/ContactMessages";
import EmailHub from "../screens/EmailHub";
import Outreach from "../screens/Outreach";
import Pipeline from "../screens/Pipeline";
import DemoSidebar from "../screens/DemoSidebar";
import { prefersReducedMotion } from "../lib/motion";
import Logo from "../components/Logo";
import AppSidebar from "../components/ui/AppSidebar";

// Page id <-> URL. The URL is the source of truth, so links, reloads and the
// back button all land on the right screen (F4).
const PAGE_PATHS = {
  dashboard: "/dashboard",
  campaigns: "/campaigns",
  emailhub: "/email-hub",
  outreach: "/outreach",
  pipeline: "/pipeline",
  analytics: "/analytics",
  settings: "/settings",
  "settings/organization": "/settings/organization",
  messages: "/messages",
  demo: "/demo",
};
const PATH_PAGES = {
  ...Object.fromEntries(Object.entries(PAGE_PATHS).map(([page, path]) => [path, page])),
  "/emailhub": "emailhub",
};
const SPLASH_KEY = "connecttr.splashShown";

const Shell = () => {
  useEffect(() => { document.title = BRAND; }, []);
  const location = useLocation();
  const navigate = useNavigate();
  const activePage = PATH_PAGES[location.pathname.replace(/\/+$/, "")] || "dashboard";
  const setActivePage = useCallback(
    (page) => navigate(PAGE_PATHS[page] || "/dashboard"),
    [navigate]
  );

  // A short welcome over the app, once per browser session. The app loads
  // underneath; any key or click ends it, and reduced motion skips it.
  const [welcome, setWelcome] = useState(() => !sessionStorage.getItem(SPLASH_KEY) && !prefersReducedMotion());

  useEffect(() => {
    sessionStorage.setItem(SPLASH_KEY, "1");
    if (!welcome) return undefined;
    const end = () => setWelcome(false);
    const timer = setTimeout(end, 1100);
    window.addEventListener("keydown", end);
    window.addEventListener("pointerdown", end);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", end);
      window.removeEventListener("pointerdown", end);
    };
  }, [welcome]);

  const renderPage = () => {
    switch (activePage) {
      case "dashboard":     return <DashboardHome onNavigate={setActivePage} />;
      case "campaigns":     return <CampaignManager onNavigate={setActivePage} />;
      case "emailhub":      return <EmailHub onNavigate={setActivePage} />;
      case "outreach":      return <Outreach onNavigate={setActivePage} />;
      case "pipeline":      return <Pipeline onNavigate={setActivePage} />;
      case "analytics":     return <AnalyticsDashboard onNavigate={setActivePage} />;
      case "settings":      return <SettingsPanel onNavigate={setActivePage} />;
      case "settings/organization": return <OrganizationSettings />;
      case "messages":      return <ContactMessages />;
      case "demo":          return <DemoSidebar />;
      default:              return <DashboardHome />;
    }
  };

  return (
    <div className="flex min-h-screen font-sans text-mist bg-ink transition-colors duration-200 relative">
      {welcome && (
        <div aria-hidden="true" className="welcome dark fixed inset-0 z-[100] bg-ink text-mist flex flex-col items-center justify-center gap-5">
          <Logo height="clamp(3rem, 8vw, 5rem)" label={BRAND} />
          <p className="text-xl">From intent to inbox.</p>
        </div>
      )}
      <AppSidebar activePage={activePage} setActivePage={setActivePage} />

      <div className="flex-1 overflow-y-auto z-10 relative">
        {renderPage()}
      </div>
    </div>
  );
};

export default Shell;
