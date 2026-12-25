import React, { useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { API_BASE_URL } from "../config";
import PublicLayout, { usePageMeta } from "../site/PublicLayout";

// Shown when the backend redirects here with ?error=... after Google sign-in
const ERROR_MESSAGES = {
  invite_only: "This Google account hasn't been invited yet. Ask an owner or admin of your organization to invite this address, or request access below.",
  oauth_failed: "Google sign-in didn't finish. Please try again.",
  account_inactive: "This account no longer has access. Ask an owner or admin of your organization if that's a mistake.",
  account_mismatch: "This address belongs to a Connecttr account that was created with a different Google account. Ask an owner or admin of your organization, or contact us.",
};

function GoogleMark() {
  return (
    <svg className="h-5 w-5 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4" />
      <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853" />
      <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" fill="#FBBC05" />
      <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335" />
    </svg>
  );
}

export default function Login() {
  usePageMeta("Sign in", "Sign in to Connecttr with your Google account.");
  const { user, loading } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const error = params.get("error");

  useEffect(() => {
    if (!loading && user) navigate("/dashboard");
  }, [user, loading, navigate]);

  return (
    <PublicLayout>
      <div className="prose-wrap pt-16 pb-6" style={{ maxWidth: "28rem" }}>
        <h1 className="serif" style={{ fontSize: "2.2rem", lineHeight: 1.1 }}>Sign in</h1>
        <p className="muted mt-3">Use the Google account your organization invited.</p>

        {error && (
          <p role="alert" className="mt-6 border-l-4 pl-4 py-2" style={{ borderColor: "#b3261e", background: "var(--s-paper-2)" }}>
            {ERROR_MESSAGES[error] || "Sign-in didn't work. Please try again."}
          </p>
        )}

        <a href={`${API_BASE_URL}/auth/login/google`} className="btn btn-quiet w-full justify-center mt-8"
          style={{ minHeight: 48, fontWeight: 500 }} aria-busy={loading || undefined}>
          <GoogleMark /> Continue with Google
        </a>

        <p className="muted mt-8 text-[0.95rem]">
          No account yet? Connecttr is invite-only during early access. <Link to="/contact?topic=access">Request access</Link>.
        </p>
        <p className="muted mt-4 text-[0.88rem]">
          By signing in you agree to the <Link to="/terms">terms of service</Link> and the <Link to="/acceptable-use">acceptable use policy</Link>,
          and confirm you've read the <Link to="/privacy">privacy policy</Link>.
        </p>
      </div>
    </PublicLayout>
  );
}
