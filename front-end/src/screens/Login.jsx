import React, { useEffect } from 'react';
import { useAuth } from '../context/AuthContext';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { MinimalAuthPage } from '../components/ui/minimal-auth-page';

// Shown when the backend redirects here with ?error=... after Google sign-in
const ERROR_MESSAGES = {
    invite_only: "Connecttr is invite-only right now. Ask an admin of your organization to invite this email.",
    oauth_failed: "Google sign-in didn't complete. Please try again.",
};

const Login = () => {
    const { user, loading } = useAuth();
    const navigate = useNavigate();
    const [params] = useSearchParams();
    const error = params.get('error');

    useEffect(() => {
        if (!loading && user) {
            navigate('/dashboard');
        }
    }, [user, loading, navigate]);

    if (loading) return null;

    return (
        <>
            {error && (
                <div
                    role="alert"
                    className="fixed top-4 left-1/2 -translate-x-1/2 z-50 max-w-md rounded-lg border border-red-400/40 bg-red-950/80 px-4 py-3 text-sm text-red-100 shadow-lg"
                >
                    {ERROR_MESSAGES[error] || "Sign-in failed. Please try again."}
                </div>
            )}
            <MinimalAuthPage />
        </>
    );
};

export default Login;
