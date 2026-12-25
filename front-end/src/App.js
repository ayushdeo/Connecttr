import React from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider } from "./context/AuthContext";
import Shell from "./layout/Shell";
import Login from "./screens/Login";
import ProtectedRoute from "./components/ProtectedRoute";
import ErrorBoundary from "./components/ErrorBoundary";
import Home from "./site/Home";
import Pricing from "./site/Pricing";
import Contact from "./site/Contact";
import { Privacy, Terms, AcceptableUse, Cookies, Security, Accessibility } from "./site/Legal";
import { NotFound, Forbidden } from "./site/StatusPages";
import PageArrival from "./site/PageArrival";

const APP_PATHS = ["/dashboard", "/campaigns", "/outreach", "/email-hub", "/emailhub", "/pipeline", "/analytics", "/settings", "/messages", "/demo"];

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        {/* inside the router: the crash page uses the site layout's links */}
        <ErrorBoundary>
          <Routes>
            {/* Public site */}
            <Route path="/" element={<Home />} />
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/contact" element={<Contact />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/acceptable-use" element={<AcceptableUse />} />
            <Route path="/cookies" element={<Cookies />} />
            <Route path="/security" element={<Security />} />
            <Route path="/accessibility" element={<Accessibility />} />

            {/* Old pages: content was folded into the pages above */}
            <Route path="/features" element={<Navigate to="/#how-it-works" replace />} />
            <Route path="/gdpr" element={<Navigate to="/privacy" replace />} />
            <Route path="/about" element={<Navigate to="/" replace />} />
            <Route path="/careers" element={<Navigate to="/contact" replace />} />
            <Route path="/changelog" element={<Navigate to="/" replace />} />

            <Route path="/login" element={<Login />} />
            <Route path="/forbidden" element={<Forbidden />} />

            {/* App */}
            {APP_PATHS.map((path) => (
              <Route key={path} path={path} element={<ProtectedRoute><Shell /></ProtectedRoute>} />
            ))}
            <Route path="/settings/organization"
              element={<ProtectedRoute roles={["owner", "admin"]}><Shell /></ProtectedRoute>} />

            <Route path="*" element={<NotFound />} />
          </Routes>
          <PageArrival />
        </ErrorBoundary>
      </BrowserRouter>
    </AuthProvider>
  );
}
